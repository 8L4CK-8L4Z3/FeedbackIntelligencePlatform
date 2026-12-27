"""Test 4 — Zero-vote suggestion scoring, visibility, rankings & division-by-zero edge cases."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from ai_engine.priority_engine import normalize_value, recalculate_all_priorities
from apps.feedback.models import PriorityCalculation, Suggestion


@pytest.mark.django_db
def test_zero_vote_suggestion_edge_cases_and_ranking(client, employee_user, theme_teletravail, theme_outils):
    # Normalization division-by-zero safety
    assert normalize_value(0.0, 0.0, 0.0) == 0.0
    assert normalize_value(5.0, 5.0, 5.0) == 100.0

    # Single zero-vote suggestion edge case (all max == min)
    s_zero = Suggestion.objects.create(
        original_title="Suggestion sans vote",
        original_description="Une proposition récente sans aucun vote pour l'instant.",
        theme=theme_teletravail,
        author=employee_user,
        vote_count=0,
        created_at=timezone.now() - timedelta(days=20),
    )
    count = recalculate_all_priorities()
    assert count == 1
    s_zero.refresh_from_db()
    calc = PriorityCalculation.objects.get(suggestion=s_zero)
    assert calc.norm_votes == 0.0
    assert 0.0 <= s_zero.priority_score <= 100.0
    # Age > 0 and theme_freq > 0 with max==min -> norm 100 each -> 0.20*100 + 0.30*100 = 50.0
    assert s_zero.priority_score == pytest.approx(50.0, abs=0.05)

    # Add a voted suggestion and verify zero-vote stays visible in list and priority ranking
    s_voted = Suggestion.objects.create(
        original_title="Suggestion populaire",
        original_description="Proposition très soutenue par l'équipe.",
        theme=theme_outils,
        author=employee_user,
        vote_count=10,
        created_at=timezone.now() - timedelta(days=5),
    )
    recalculate_all_priorities()
    s_zero.refresh_from_db()
    s_voted.refresh_from_db()
    assert 0.0 <= s_zero.priority_score <= 100.0
    assert s_voted.priority_score > s_zero.priority_score

    client.force_login(employee_user)
    list_resp = client.get(reverse("feedback:list"))
    assert list_resp.status_code == 200
    assert "Suggestion sans vote" in list_resp.content.decode("utf-8")

    prio_resp = client.get(reverse("feedback:priorities"))
    assert prio_resp.status_code == 200
    assert "Suggestion sans vote" in prio_resp.content.decode("utf-8")
