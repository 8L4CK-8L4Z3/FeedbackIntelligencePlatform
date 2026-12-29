"""Celery background tasks for AI analysis, priority scoring, and clustering.

All callers MUST dispatch these tasks via ``transaction.on_commit(...)``.
"""

from __future__ import annotations

import logging

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=2, default_retry_delay=5)
def analyze_suggestion_task(self, suggestion_id: int) -> dict:
    """Keep the single-suggestion API and use the same pipeline as file imports."""
    result = analyze_batch([suggestion_id])
    if not result:
        logger.warning("Suggestion %s introuvable lors de l'analyse IA.", suggestion_id)
        return {"status": "missing", "suggestion_id": suggestion_id}
    return result[0]


@shared_task
def analyze_import_task(suggestion_ids: list[int]) -> int:
    """Run batch AI analysis and a single priority refresh for imported suggestions."""
    return len(analyze_batch(suggestion_ids))


def analyze_batch(suggestion_ids: list[int]) -> list[dict]:
    """Fit TF-IDF and refresh global ranking once per uploaded file."""
    from ai_engine.priority_engine import recalculate_all_priorities
    from ai_engine.text_preprocessor import extract_keywords_tfidf
    from apps.feedback.models import Suggestion

    items = list(Suggestion.objects.filter(pk__in=suggestion_ids).order_by("pk"))
    if not items:
        return []
    corpus = {
        pk: f"{title} {description}"
        for pk, title, description in Suggestion.objects.order_by("pk").values_list(
            "pk", "original_title", "original_description"
        )
    }
    keywords = dict(
        zip(corpus, extract_keywords_tfidf(list(corpus.values()), top_k=5), strict=True)
    )
    results = [_analyze_one(item, keywords[item.pk]) for item in items]
    recalculate_all_priorities()
    return results


def _analyze_one(suggestion, kw_list: list[str]) -> dict:
    from ai_engine.embedding_service import embed_passage
    from ai_engine.sentiment_analyzer import analyze_sentiment
    from ai_engine.text_preprocessor import preprocess_text
    from apps.feedback.models import SentimentAnalysis, Suggestion

    combined = f"{suggestion.original_title}. {suggestion.original_description}"
    preprocessed = preprocess_text(combined, remove_stop_words=True)
    embedding = embed_passage(combined)
    sentiment = analyze_sentiment(combined)

    Suggestion.objects.filter(pk=suggestion.pk).update(
        preprocessed_text=preprocessed,
        keywords=kw_list,
        embedding=embedding,
    )
    SentimentAnalysis.objects.update_or_create(
        suggestion=suggestion,
        defaults={
            "label": sentiment.label,
            "confidence": sentiment.confidence,
            "raw_probabilities": sentiment.raw_probabilities,
            "model_name": sentiment.model_name,
            "analyzed_at": timezone.now(),
        },
    )
    return {
        "status": "ok",
        "suggestion_id": suggestion.pk,
        "sentiment": sentiment.label,
        "confidence": sentiment.confidence,
    }


@shared_task
def recalculate_priorities_task() -> int:
    """Recalculate priority scores and breakdowns for all suggestions."""
    from ai_engine.priority_engine import recalculate_all_priorities

    return recalculate_all_priorities()


@shared_task
def recluster_suggestions_task(similarity_threshold: float | None = None) -> dict:
    """Run cosine Agglomerative Clustering preserving manual overrides."""
    from ai_engine.clustering_service import run_semantic_clustering

    return run_semantic_clustering(similarity_threshold=similarity_threshold)
