"""Test 1 — Duplicate Voting enforcement (DB constraint + HTTP 409 + unchanged vote_count)."""

import pytest
from django.db import IntegrityError
from django.urls import reverse

from apps.feedback.models import Suggestion, Vote


@pytest.mark.django_db
def test_duplicate_voting_rejected_http_and_db(client, employee_user, theme_teletravail):
    suggestion = Suggestion.objects.create(
        original_title="Harmoniser le télétravail",
        original_description="Proposer deux jours communs entre les équipes.",
        theme=theme_teletravail,
        author=employee_user,
    )
    client.force_login(employee_user)
    url = reverse("feedback:vote", args=[suggestion.pk])

    # First vote succeeds
    resp1 = client.post(url, HTTP_HX_REQUEST="true")
    assert resp1.status_code == 200
    suggestion.refresh_from_db()
    assert suggestion.vote_count == 1
    assert Vote.objects.filter(suggestion=suggestion, user=employee_user).count() == 1

    # Second vote by same employee is rejected with HTTP 409 and vote_count stays 1
    resp2 = client.post(url, HTTP_HX_REQUEST="true")
    assert resp2.status_code == 409
    suggestion.refresh_from_db()
    assert suggestion.vote_count == 1
    assert Vote.objects.filter(suggestion=suggestion, user=employee_user).count() == 1

    # DB UniqueConstraint enforces uniqueness directly as well
    with pytest.raises(IntegrityError):
        Vote.objects.create(suggestion=suggestion, user=employee_user)
