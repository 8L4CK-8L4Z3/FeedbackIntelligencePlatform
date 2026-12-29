"""Transactional domain services for suggestions, voting, and status workflows."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.feedback.models import StatusHistory, Suggestion, SuggestionGroup, Theme, Vote
from apps.feedback.tasks import analyze_suggestion_task, recalculate_priorities_task


class DuplicateVoteError(Exception):
    """Raised when an employee attempts to vote more than once for a suggestion."""


def create_suggestion(
    *,
    title: str,
    description: str,
    theme: Theme,
    author,
    is_anonymous: bool = False,
    imported_by=None,
) -> Suggestion:
    """Create a suggestion atomically and dispatch AI analysis after commit.

    File imports pass ``imported_by`` so one batch analysis task is scheduled
    for the entire transaction instead of one task per row.
    """
    if imported_by is not None and not imported_by.is_hr_or_admin:
        raise PermissionDenied
    with transaction.atomic():
        suggestion = Suggestion.objects.create(
            original_title=title.strip(),
            original_description=description.strip(),
            theme=theme,
            author=author,
            is_anonymous=is_anonymous,
            status=Suggestion.Status.RECU,
        )
        StatusHistory.objects.create(
            suggestion=suggestion,
            previous_status=None,
            new_status=Suggestion.Status.RECU,
            changed_at=suggestion.created_at,
            changed_by=imported_by or author,
            comment="Import de fichier." if imported_by else "Soumission initiale de la suggestion.",
        )
        suggestion_id = suggestion.pk
        if imported_by is None:
            transaction.on_commit(lambda: analyze_suggestion_task.delay(suggestion_id))
    return suggestion


def cast_vote(*, suggestion_id: int, user) -> Suggestion:
    """Record a single vote per employee per suggestion atomically.

    Uses ``select_for_update()``, DB ``UniqueConstraint``, and ``F('vote_count') + 1``.
    Schedules priority recalculation via ``transaction.on_commit(...)``.
    """
    try:
        with transaction.atomic():
            suggestion = Suggestion.objects.select_for_update().get(pk=suggestion_id)
            if Vote.objects.filter(suggestion=suggestion, user=user).exists():
                raise DuplicateVoteError(
                    f"Vote refusé : vous avez déjà voté pour {suggestion.reference_code}."
                )
            Vote.objects.create(suggestion=suggestion, user=user)
            Suggestion.objects.filter(pk=suggestion.pk).update(vote_count=F("vote_count") + 1)
            suggestion.refresh_from_db()
            if suggestion.group_id:
                SuggestionGroup.objects.filter(pk=suggestion.group_id).update(
                    total_votes=F("total_votes") + 1
                )
            transaction.on_commit(lambda: recalculate_priorities_task.delay())
            return suggestion
    except IntegrityError as exc:
        raise DuplicateVoteError("Vote refusé : un vote existe déjà pour cette suggestion.") from exc


def transition_suggestion_status(
    *,
    suggestion_id: int,
    new_status: str,
    user,
    comment: str = "",
    changed_at=None,
) -> Suggestion:
    """Transition a suggestion's workflow status atomically with audit history."""
    if not (user.is_hr_or_admin):
        raise PermissionDenied("Seuls les Responsables RH et Administrateurs peuvent changer le statut.")

    valid_statuses = {choice[0] for choice in Suggestion.Status.choices}
    if new_status not in valid_statuses:
        raise ValueError(f"Statut invalide : {new_status}")

    ts = changed_at or timezone.now()

    with transaction.atomic():
        suggestion = Suggestion.objects.select_for_update().get(pk=suggestion_id)
        previous_status = suggestion.status

        if previous_status == new_status:
            return suggestion

        update_fields = ["status", "updated_at"]
        suggestion.status = new_status

        if new_status == Suggestion.Status.ETUDIE:
            suggestion.studied_at = ts
            update_fields.append("studied_at")
        elif new_status == Suggestion.Status.RETENU:
            suggestion.accepted_at = ts
            if suggestion.studied_at is None:
                suggestion.studied_at = ts
                update_fields.append("studied_at")
            update_fields.append("accepted_at")
        elif new_status == Suggestion.Status.REALISE:
            suggestion.implemented_at = ts
            if suggestion.studied_at is None:
                suggestion.studied_at = ts
                update_fields.append("studied_at")
            if suggestion.accepted_at is None:
                suggestion.accepted_at = ts
                update_fields.append("accepted_at")
            update_fields.append("implemented_at")

        suggestion.save(update_fields=update_fields)

        StatusHistory.objects.create(
            suggestion=suggestion,
            previous_status=previous_status,
            new_status=new_status,
            changed_at=ts,
            changed_by=user,
            comment=(comment or "").strip(),
        )
        transaction.on_commit(lambda: recalculate_priorities_task.delay())
        return suggestion
