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
    """Run preprocessing, TF-IDF keywords, sentiment, E5 passage embedding, and priority recalc."""
    from ai_engine.embedding_service import embed_passage
    from ai_engine.priority_engine import recalculate_all_priorities
    from ai_engine.sentiment_analyzer import analyze_sentiment
    from ai_engine.text_preprocessor import extract_keywords_tfidf, preprocess_text
    from apps.feedback.models import SentimentAnalysis, Suggestion

    try:
        suggestion = Suggestion.objects.get(pk=suggestion_id)
    except Suggestion.DoesNotExist:
        logger.warning("Suggestion %s introuvable lors de l'analyse IA.", suggestion_id)
        return {"status": "missing", "suggestion_id": suggestion_id}

    combined = f"{suggestion.original_title}. {suggestion.original_description}"
    preprocessed = preprocess_text(combined, remove_stop_words=True)

    corpus_texts = list(
        Suggestion.objects.order_by("pk").values_list("original_title", "original_description")
    )
    doc_texts = [f"{t} {d}" for t, d in corpus_texts]
    pks = list(Suggestion.objects.order_by("pk").values_list("pk", flat=True))
    kw_list: list[str] = []
    if suggestion.pk in pks and doc_texts:
        all_kws = extract_keywords_tfidf(doc_texts, top_k=5)
        kw_list = all_kws[pks.index(suggestion.pk)]
    else:
        kw_list = extract_keywords_tfidf([combined], top_k=5)[0]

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
    recalculate_all_priorities()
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
