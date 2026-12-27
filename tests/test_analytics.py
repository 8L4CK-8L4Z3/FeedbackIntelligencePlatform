"""Test 6 — Exact processing-time analysis across themes separating completed vs in-progress."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.analytics.services import get_processing_time_metrics
from apps.feedback.models import Suggestion


@pytest.mark.django_db
def test_processing_time_analysis_exact_averages(employee_user, theme_teletravail, theme_outils):
    base = timezone.now() - timedelta(days=100)

    # Theme 1 (Conditions de travail): 1 completed (2+4+6 = 12 days) + 1 in-progress (6 days to ETUDIE)
    Suggestion.objects.create(
        original_title="T1 Complétée",
        original_description="Desc",
        theme=theme_teletravail,
        author=employee_user,
        status=Suggestion.Status.REALISE,
        created_at=base,
        studied_at=base + timedelta(days=2),
        accepted_at=base + timedelta(days=6),
        implemented_at=base + timedelta(days=12),
    )
    Suggestion.objects.create(
        original_title="T1 En cours",
        original_description="Desc",
        theme=theme_teletravail,
        author=employee_user,
        status=Suggestion.Status.ETUDIE,
        created_at=base,
        studied_at=base + timedelta(days=6),
    )

    # Theme 2 (Outils numériques): 1 completed (4+6+10 = 20 days)
    Suggestion.objects.create(
        original_title="T2 Complétée",
        original_description="Desc",
        theme=theme_outils,
        author=employee_user,
        status=Suggestion.Status.REALISE,
        created_at=base,
        studied_at=base + timedelta(days=4),
        accepted_at=base + timedelta(days=10),
        implemented_at=base + timedelta(days=20),
    )

    metrics = get_processing_time_metrics()
    overall = metrics["overall"]

    assert overall["completed_count"] == 2
    assert overall["in_progress_count"] == 1
    assert overall["avg_recu_etudie"] == pytest.approx(4.0, abs=0.05)  # (2 + 6 + 4) / 3
    assert overall["avg_etudie_retenu"] == pytest.approx(5.0, abs=0.05)  # (4 + 6) / 2
    assert overall["avg_retenu_realise"] == pytest.approx(8.0, abs=0.05)  # (6 + 10) / 2
    assert overall["avg_total_realise"] == pytest.approx(16.0, abs=0.05)  # (12 + 20) / 2

    by_name = {row["theme_name"]: row for row in metrics["per_theme"]}
    t1 = by_name[theme_teletravail.name]
    assert t1["completed_count"] == 1
    assert t1["in_progress_count"] == 1
    assert t1["avg_recu_etudie"] == pytest.approx(4.0, abs=0.05)
    assert t1["avg_total_realise"] == pytest.approx(12.0, abs=0.05)

    t2 = by_name[theme_outils.name]
    assert t2["completed_count"] == 1
    assert t2["in_progress_count"] == 0
    assert t2["avg_total_realise"] == pytest.approx(20.0, abs=0.05)
