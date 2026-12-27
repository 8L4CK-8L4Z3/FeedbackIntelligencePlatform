from __future__ import annotations

from django.db.models import QuerySet

from apps.feedback.models import SentimentAnalysis, Suggestion


def filter_suggestions(params) -> tuple[QuerySet, dict]:
    """Filter suggestions by date range, theme(s), status, and sentiment.

    Accepts a Django ``QueryDict`` or plain ``dict``.
    Returns ``(queryset, normalized_filters_dict)``.
    """
    qs = Suggestion.objects.select_related(
        "theme", "author", "sentiment_analysis", "group", "priority_calculation"
    ).order_by("-priority_score", "-created_at")

    date_from = (params.get("date_from") or "").strip()
    date_to = (params.get("date_to") or "").strip()
    status = (params.get("status") or "").strip()
    sentiment = (params.get("sentiment") or "").strip()

    if hasattr(params, "getlist"):
        raw_themes = params.getlist("theme")
    else:
        t = params.get("theme")
        raw_themes = t if isinstance(t, list) else ([t] if t else [])
    theme_ids = [int(t) for t in raw_themes if str(t).isdigit()]

    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    if theme_ids:
        qs = qs.filter(theme_id__in=theme_ids)
    if status in dict(Suggestion.Status.choices):
        qs = qs.filter(status=status)
    if sentiment in dict(SentimentAnalysis.Label.choices):
        qs = qs.filter(sentiment_analysis__label=sentiment)

    normalized = {
        "date_from": date_from,
        "date_to": date_to,
        "theme": [str(i) for i in theme_ids],
        "status": status if status in dict(Suggestion.Status.choices) else "",
        "sentiment": sentiment if sentiment in dict(SentimentAnalysis.Label.choices) else "",
    }
    return qs, normalized
