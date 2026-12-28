"""Dynamic PostgreSQL analytics services for KPIs, processing times, and Chart.js data."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from apps.feedback.models import SentimentAnalysis, Suggestion, Theme


def _avg_days(deltas: list[float]) -> float | None:
    if not deltas:
        return None
    return round(sum(deltas) / len(deltas), 1)


def get_processing_time_metrics(queryset=None) -> dict:
    """Compute exact processing delays strictly from actual milestone timestamps.

    Separates completed (Réalisé) from in-progress (Reçu, Étudié, Retenu) suggestions.
    """
    qs = queryset if queryset is not None else Suggestion.objects.all()
    suggestions = list(qs.select_related("theme"))

    overall_recu_etudie: list[float] = []
    overall_etudie_retenu: list[float] = []
    overall_retenu_realise: list[float] = []
    overall_recu_realise: list[float] = []

    by_theme_data: dict[int, dict] = defaultdict(
        lambda: {
            "theme_id": 0,
            "theme_name": "",
            "theme_color": "#6366F1",
            "total": 0,
            "completed_count": 0,
            "in_progress_count": 0,
            "recu_etudie": [],
            "etudie_retenu": [],
            "retenu_realise": [],
            "recu_realise": [],
        }
    )

    for s in suggestions:
        entry = by_theme_data[s.theme_id]
        entry["theme_id"] = s.theme_id
        entry["theme_name"] = s.theme.name
        entry["theme_color"] = s.theme.color
        entry["total"] += 1

        if s.status == Suggestion.Status.REALISE:
            entry["completed_count"] += 1
        else:
            entry["in_progress_count"] += 1

        if s.studied_at and s.created_at and s.studied_at >= s.created_at:
            d = (s.studied_at - s.created_at).total_seconds() / 86400.0
            overall_recu_etudie.append(d)
            entry["recu_etudie"].append(d)

        if s.accepted_at and s.studied_at and s.accepted_at >= s.studied_at:
            d = (s.accepted_at - s.studied_at).total_seconds() / 86400.0
            overall_etudie_retenu.append(d)
            entry["etudie_retenu"].append(d)

        if s.implemented_at and s.accepted_at and s.implemented_at >= s.accepted_at:
            d = (s.implemented_at - s.accepted_at).total_seconds() / 86400.0
            overall_retenu_realise.append(d)
            entry["retenu_realise"].append(d)

        if s.status == Suggestion.Status.REALISE and s.implemented_at and s.created_at and s.implemented_at >= s.created_at:
            d = (s.implemented_at - s.created_at).total_seconds() / 86400.0
            overall_recu_realise.append(d)
            entry["recu_realise"].append(d)

    per_theme = []
    for data in sorted(by_theme_data.values(), key=lambda x: x["theme_name"]):
        per_theme.append(
            {
                "theme_id": data["theme_id"],
                "theme_name": data["theme_name"],
                "theme_color": data["theme_color"],
                "total": data["total"],
                "completed_count": data["completed_count"],
                "in_progress_count": data["in_progress_count"],
                "avg_recu_etudie": _avg_days(data["recu_etudie"]),
                "avg_etudie_retenu": _avg_days(data["etudie_retenu"]),
                "avg_retenu_realise": _avg_days(data["retenu_realise"]),
                "avg_total_realise": _avg_days(data["recu_realise"]),
            }
        )

    return {
        "overall": {
            "total": len(suggestions),
            "completed_count": sum(1 for s in suggestions if s.status == Suggestion.Status.REALISE),
            "in_progress_count": sum(1 for s in suggestions if s.status != Suggestion.Status.REALISE),
            "avg_recu_etudie": _avg_days(overall_recu_etudie),
            "avg_etudie_retenu": _avg_days(overall_etudie_retenu),
            "avg_retenu_realise": _avg_days(overall_retenu_realise),
            "avg_total_realise": _avg_days(overall_recu_realise),
        },
        "per_theme": per_theme,
    }


def get_dashboard_kpis() -> dict:
    """Compute all dashboard KPI cards dynamically from PostgreSQL."""
    agg = Suggestion.objects.aggregate(
        total=Count("id"),
        recues=Count("id", filter=Q(status=Suggestion.Status.RECU)),
        etudiees=Count("id", filter=Q(status=Suggestion.Status.ETUDIE)),
        retenues=Count("id", filter=Q(status=Suggestion.Status.RETENU)),
        realisees=Count("id", filter=Q(status=Suggestion.Status.REALISE)),
        total_votes=Sum("vote_count"),
        avg_priority=Avg("priority_score"),
    )
    total = agg["total"] or 0
    realisees = agg["realisees"] or 0
    realization_rate = round((realisees * 100.0) / total, 1) if total else 0.0

    processing = get_processing_time_metrics()
    top_themes = list(
        Theme.objects.annotate(
            cnt=Count("suggestions"),
            votes=Sum("suggestions__vote_count"),
        )
        .filter(cnt__gt=0)
        .order_by("-cnt", "-votes")[:5]
    )

    return {
        "total": total,
        "recues": agg["recues"] or 0,
        "etudiees": agg["etudiees"] or 0,
        "retenues": agg["retenues"] or 0,
        "realisees": realisees,
        "total_votes": agg["total_votes"] or 0,
        "avg_priority": round(agg["avg_priority"] or 0.0, 1),
        "avg_processing_days": processing["overall"]["avg_total_realise"],
        "realization_rate": realization_rate,
        "top_themes": top_themes,
        "zero_vote_count": Suggestion.objects.filter(vote_count=0).count(),
    }


def get_chart_payloads() -> dict:
    """Return dynamic JSON datasets for all 6 dashboard Chart.js visualizations."""
    # 1. Sentiment distribution
    sent_counts = {
        row["label"]: row["cnt"]
        for row in SentimentAnalysis.objects.values("label").annotate(cnt=Count("id"))
    }
    sentiment_distribution = {
        "labels": ["Positif", "Neutre", "Négatif"],
        "codes": [
            SentimentAnalysis.Label.POSITIF,
            SentimentAnalysis.Label.NEUTRE,
            SentimentAnalysis.Label.NEGATIF,
        ],
        "values": [
            sent_counts.get(SentimentAnalysis.Label.POSITIF, 0),
            sent_counts.get(SentimentAnalysis.Label.NEUTRE, 0),
            sent_counts.get(SentimentAnalysis.Label.NEGATIF, 0),
        ],
    }

    # 2. Suggestions by theme
    themes_qs = list(
        Theme.objects.annotate(cnt=Count("suggestions"))
        .filter(cnt__gt=0)
        .order_by("-cnt", "name")
    )
    suggestions_by_theme = {
        "labels": [t.name for t in themes_qs],
        "ids": [t.pk for t in themes_qs],
        "colors": [t.color for t in themes_qs],
        "values": [t.cnt for t in themes_qs],
    }

    # 3. Monthly evolution (last 12 months)
    now = timezone.now()
    month_keys: list[tuple[int, int]] = []
    cur_y, cur_m = now.year, now.month
    for _ in range(12):
        month_keys.append((cur_y, cur_m))
        cur_m -= 1
        if cur_m == 0:
            cur_m = 12
            cur_y -= 1
    month_keys.reverse()

    start_date = (now - timedelta(days=370)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_rows = (
        Suggestion.objects.filter(created_at__gte=start_date)
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(cnt=Count("id"))
    )
    monthly_map = {(r["month"].year, r["month"].month): r["cnt"] for r in monthly_rows if r["month"]}
    french_months = ["Jan", "Fév", "Mar", "Avr", "Mai", "Jun", "Jul", "Aoû", "Sep", "Oct", "Nov", "Déc"]
    monthly_evolution = {
        "labels": [f"{french_months[m - 1]} {str(y)[2:]}" for y, m in month_keys],
        "values": [monthly_map.get((y, m), 0) for y, m in month_keys],
    }

    # 4. Status distribution
    status_counts = {
        row["status"]: row["cnt"]
        for row in Suggestion.objects.values("status").annotate(cnt=Count("id"))
    }
    status_distribution = {
        "labels": ["Reçu", "Étudié", "Retenu", "Réalisé"],
        "codes": [
            Suggestion.Status.RECU,
            Suggestion.Status.ETUDIE,
            Suggestion.Status.RETENU,
            Suggestion.Status.REALISE,
        ],
        "values": [
            status_counts.get(Suggestion.Status.RECU, 0),
            status_counts.get(Suggestion.Status.ETUDIE, 0),
            status_counts.get(Suggestion.Status.RETENU, 0),
            status_counts.get(Suggestion.Status.REALISE, 0),
        ],
    }

    # 5. Priority distribution
    prio_counts = {
        row["priority_level"]: row["cnt"]
        for row in Suggestion.objects.values("priority_level").annotate(cnt=Count("id"))
    }
    priority_distribution = {
        "labels": ["Critique", "Élevée", "Moyenne", "Faible"],
        "codes": [
            Suggestion.PriorityLevel.CRITIQUE,
            Suggestion.PriorityLevel.ELEVEE,
            Suggestion.PriorityLevel.MOYENNE,
            Suggestion.PriorityLevel.FAIBLE,
        ],
        "values": [
            prio_counts.get(Suggestion.PriorityLevel.CRITIQUE, 0),
            prio_counts.get(Suggestion.PriorityLevel.ELEVEE, 0),
            prio_counts.get(Suggestion.PriorityLevel.MOYENNE, 0),
            prio_counts.get(Suggestion.PriorityLevel.FAIBLE, 0),
        ],
    }

    # 6. Average processing delay by theme (days, completed only)
    processing = get_processing_time_metrics()
    delay_themes = [row for row in processing["per_theme"] if row["avg_total_realise"] is not None]
    delay_themes.sort(key=lambda r: r["avg_total_realise"], reverse=True)
    processing_delay_by_theme = {
        "labels": [r["theme_name"] for r in delay_themes],
        "ids": [r["theme_id"] for r in delay_themes],
        "colors": [r["theme_color"] for r in delay_themes],
        "values": [r["avg_total_realise"] for r in delay_themes],
    }

    return {
        "sentiment_distribution": sentiment_distribution,
        "suggestions_by_theme": suggestions_by_theme,
        "monthly_evolution": monthly_evolution,
        "status_distribution": status_distribution,
        "priority_distribution": priority_distribution,
        "processing_delay_by_theme": processing_delay_by_theme,
    }
