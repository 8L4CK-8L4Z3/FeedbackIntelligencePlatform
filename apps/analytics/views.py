from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from apps.analytics.services import (
    get_chart_payloads,
    get_dashboard_kpis,
    get_processing_time_metrics,
)
from apps.feedback.models import Suggestion


@login_required
def dashboard_view(request):
    kpis = get_dashboard_kpis()
    recent_suggestions = (
        Suggestion.objects.select_related("theme", "sentiment_analysis")
        .order_by("-created_at")[:6]
    )
    top_priorities = (
        Suggestion.objects.exclude(status=Suggestion.Status.REALISE)
        .select_related("theme", "sentiment_analysis")
        .order_by("-priority_score")[:5]
    )
    return render(
        request,
        "analytics/dashboard.html",
        {
            "kpis": kpis,
            "recent_suggestions": recent_suggestions,
            "top_priorities": top_priorities,
        },
    )


@login_required
def charts_api_view(request):
    return JsonResponse(get_chart_payloads())


@login_required
def realizations_view(request):
    metrics = get_processing_time_metrics()
    suggestions_by_status = {
        "RECU": Suggestion.objects.filter(status=Suggestion.Status.RECU).select_related("theme", "sentiment_analysis").order_by("-priority_score"),
        "ETUDIE": Suggestion.objects.filter(status=Suggestion.Status.ETUDIE).select_related("theme", "sentiment_analysis").order_by("-priority_score"),
        "RETENU": Suggestion.objects.filter(status=Suggestion.Status.RETENU).select_related("theme", "sentiment_analysis").order_by("-priority_score"),
        "REALISE": Suggestion.objects.filter(status=Suggestion.Status.REALISE).select_related("theme", "sentiment_analysis").order_by("-implemented_at", "-updated_at"),
    }
    return render(
        request,
        "analytics/realizations.html",
        {
            "metrics": metrics,
            "columns": [
                ("RECU", "Reçu", suggestions_by_status["RECU"]),
                ("ETUDIE", "Étudié", suggestions_by_status["ETUDIE"]),
                ("RETENU", "Retenu", suggestions_by_status["RETENU"]),
                ("REALISE", "Réalisé", suggestions_by_status["REALISE"]),
            ],
            "statuses": Suggestion.Status.choices,
        },
    )
