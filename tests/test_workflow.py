"""Test 5 — 4-step workflow transitions, StatusHistory, and cached milestone timestamps."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.feedback.models import StatusHistory, Suggestion
from apps.feedback.services import transition_suggestion_status


@pytest.mark.django_db
def test_full_status_workflow_records_history_and_milestones(hr_user, employee_user, theme_teletravail):
    t0 = timezone.now() - timedelta(days=30)
    t1 = t0 + timedelta(days=5)
    t2 = t1 + timedelta(days=7)
    t3 = t2 + timedelta(days=10)

    suggestion = Suggestion.objects.create(
        original_title="Climatisation salle Est",
        original_description="Régler le thermostat.",
        theme=theme_teletravail,
        author=employee_user,
        status=Suggestion.Status.RECU,
        created_at=t0,
    )
    StatusHistory.objects.create(
        suggestion=suggestion,
        previous_status=None,
        new_status=Suggestion.Status.RECU,
        changed_at=t0,
        changed_by=employee_user,
    )

    transition_suggestion_status(
        suggestion_id=suggestion.pk,
        new_status=Suggestion.Status.ETUDIE,
        user=hr_user,
        comment="Prise en charge RH.",
        changed_at=t1,
    )
    transition_suggestion_status(
        suggestion_id=suggestion.pk,
        new_status=Suggestion.Status.RETENU,
        user=hr_user,
        comment="Validée pour déploiement.",
        changed_at=t2,
    )
    transition_suggestion_status(
        suggestion_id=suggestion.pk,
        new_status=Suggestion.Status.REALISE,
        user=hr_user,
        comment="Déployée avec succès.",
        changed_at=t3,
    )

    suggestion.refresh_from_db()
    assert suggestion.status == Suggestion.Status.REALISE
    assert suggestion.studied_at == t1
    assert suggestion.accepted_at == t2
    assert suggestion.implemented_at == t3

    history = list(suggestion.status_history.order_by("changed_at"))
    assert len(history) == 4
    assert [h.new_status for h in history] == ["RECU", "ETUDIE", "RETENU", "REALISE"]
    assert history[1].previous_status == "RECU"
    assert history[2].previous_status == "ETUDIE"
    assert history[3].previous_status == "RETENU"
    assert history[3].changed_by == hr_user
