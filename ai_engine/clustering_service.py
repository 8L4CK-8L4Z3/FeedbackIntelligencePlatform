"""Semantic clustering, pgvector similarity search, and human-override-safe curation."""

from __future__ import annotations

import logging
from collections import defaultdict

import numpy as np
from django.db import transaction
from pgvector.django import CosineDistance
from sklearn.cluster import AgglomerativeClustering

from ai_engine.embedding_service import embed_passage
from ai_engine.text_preprocessor import extract_group_keywords
from apps.feedback.models import GroupMergeHistory, PriorityConfig, Suggestion, SuggestionGroup

logger = logging.getLogger(__name__)


def _build_group_name(keywords: list[str], fallback_idx: int) -> str:
    if keywords:
        head = " · ".join(kw.capitalize() for kw in keywords[:3])
        return head[:200]
    return f"Groupe thématique #{fallback_idx}"


def run_semantic_clustering(similarity_threshold: float | None = None) -> dict[str, int]:
    """Cluster non-overridden suggestions using Agglomerative Clustering on cosine distance.

    Invariants:
    - Any suggestion with ``is_manual_override=True`` is NEVER reassigned or touched.
    - Any group with ``is_manual_override=True`` is NEVER deleted or overwritten.
    - Original titles, descriptions, submission dates, and votes are NEVER modified.
    """
    config = PriorityConfig.get_solo()
    threshold = similarity_threshold if similarity_threshold is not None else float(config.similarity_threshold)
    threshold = max(0.10, min(0.99, threshold))
    distance_threshold = 1.0 - threshold

    # Ensure non-overridden suggestions have embeddings
    candidates = list(Suggestion.objects.filter(is_manual_override=False).order_by("pk"))
    if not candidates:
        return {"groups_created": 0, "suggestions_clustered": 0, "protected_skipped": Suggestion.objects.filter(is_manual_override=True).count()}

    vectors: list[np.ndarray] = []
    for s in candidates:
        if s.embedding is None:
            vec = embed_passage(f"{s.original_title}. {s.original_description}")
            Suggestion.objects.filter(pk=s.pk).update(embedding=vec)
            s.embedding = vec
        vectors.append(np.asarray(s.embedding, dtype=np.float32))

    matrix = np.vstack(vectors)
    if len(candidates) == 1:
        labels = [0]
    else:
        clustering = AgglomerativeClustering(
            n_clusters=None,
            metric="cosine",
            linkage="average",
            distance_threshold=distance_threshold,
        )
        labels = clustering.fit_predict(matrix).tolist()

    clusters: dict[int, list[Suggestion]] = defaultdict(list)
    for suggestion, cluster_id in zip(candidates, labels, strict=True):
        clusters[int(cluster_id)].append(suggestion)

    protected_skipped = Suggestion.objects.filter(is_manual_override=True).count()

    with transaction.atomic():
        # Detach only non-overridden suggestions from auto groups
        Suggestion.objects.filter(is_manual_override=False).update(group=None)

        # Delete empty non-overridden groups only (keep manually curated groups intact)
        SuggestionGroup.objects.filter(is_manual_override=False).delete()

        groups_created = 0
        # Sort clusters largest-first for clean naming
        for idx, (_, members) in enumerate(
            sorted(clusters.items(), key=lambda kv: len(kv[1]), reverse=True),
            start=1,
        ):
            texts = [f"{m.original_title} {m.original_description}" for m in members]
            keywords = extract_group_keywords(texts, top_k=6)
            name = _build_group_name(keywords, idx)
            group = SuggestionGroup.objects.create(
                name=name,
                description=f"Regroupement automatique (seuil cosinus ≥ {threshold:.2f}).",
                keywords=keywords,
                is_manual_override=False,
                suggestion_count=len(members),
                total_votes=sum(m.vote_count for m in members),
            )
            Suggestion.objects.filter(pk__in=[m.pk for m in members], is_manual_override=False).update(
                group=group
            )
            groups_created += 1

        # Refresh stats for any preserved manual groups
        for manual_group in SuggestionGroup.objects.filter(is_manual_override=True):
            manual_group.recompute_stats()

    return {
        "groups_created": groups_created,
        "suggestions_clustered": len(candidates),
        "protected_skipped": protected_skipped,
    }


def merge_groups(source_group_ids: list[int], target_group_id: int, merged_by) -> SuggestionGroup:
    """Atomically merge one or more source groups into a target group.

    Guarantees:
    - Locks source and target rows with ``select_for_update()``.
    - Preserves every original suggestion, description, creation date, and vote.
    - Marks moved suggestions and target group as ``is_manual_override=True``.
    - Logs an immutable ``GroupMergeHistory`` record for every merged source group.
    - Recomputes target group statistics and keywords.
    """
    unique_sources = sorted({int(gid) for gid in source_group_ids if int(gid) != int(target_group_id)})
    if not unique_sources:
        raise ValueError("Sélectionnez au moins un groupe source différent du groupe cible.")

    with transaction.atomic():
        target = SuggestionGroup.objects.select_for_update().get(pk=target_group_id)
        sources = list(
            SuggestionGroup.objects.select_for_update().filter(pk__in=unique_sources).order_by("pk")
        )
        if not sources:
            raise ValueError("Aucun groupe source valide trouvé.")

        for source in sources:
            moved_qs = Suggestion.objects.select_for_update().filter(group=source)
            moved_ids = list(moved_qs.values_list("id", flat=True))
            moved_qs.update(group=target, is_manual_override=True)

            GroupMergeHistory.objects.create(
                source_group_id=source.pk,
                source_group_name=source.name,
                target_group=target,
                target_group_name=target.name,
                moved_suggestion_ids=moved_ids,
                merged_by=merged_by,
            )
            source.delete()

        # Also protect existing members already inside target group
        Suggestion.objects.filter(group=target).update(is_manual_override=True)

        target.is_manual_override = True
        texts = [f"{s.original_title} {s.original_description}" for s in target.suggestions.all()]
        if texts:
            target.keywords = extract_group_keywords(texts, top_k=6)
        target.save(update_fields=["is_manual_override", "keywords", "updated_at"])
        target.recompute_stats()
        return target


def move_suggestion_to_group(
    suggestion_id: int,
    target_group_id: int | None,
    user,
    new_group_name: str | None = None,
) -> Suggestion:
    """Move a suggestion into an existing group or detach it into a new standalone group.

    Marks both the suggestion and the target group as ``is_manual_override=True``.
    """
    with transaction.atomic():
        suggestion = Suggestion.objects.select_for_update().get(pk=suggestion_id)
        old_group = suggestion.group

        if target_group_id is None:
            texts = [f"{suggestion.original_title} {suggestion.original_description}"]
            kws = extract_group_keywords(texts, top_k=5)
            name = (new_group_name or "").strip() or f"Groupe manuel — {suggestion.reference_code}"
            target_group = SuggestionGroup.objects.create(
                name=name[:200],
                description="Groupe créé manuellement suite à un détachement.",
                keywords=kws,
                is_manual_override=True,
                suggestion_count=0,
                total_votes=0,
            )
        else:
            target_group = SuggestionGroup.objects.select_for_update().get(pk=target_group_id)
            target_group.is_manual_override = True
            target_group.save(update_fields=["is_manual_override", "updated_at"])

        if old_group and old_group.pk != target_group.pk:
            GroupMergeHistory.objects.create(
                source_group_id=old_group.pk,
                source_group_name=f"{old_group.name} (déplacement {suggestion.reference_code})",
                target_group=target_group,
                target_group_name=target_group.name,
                moved_suggestion_ids=[suggestion.pk],
                merged_by=user,
            )

        suggestion.group = target_group
        suggestion.is_manual_override = True
        suggestion.save(update_fields=["group", "is_manual_override", "updated_at"])

        target_group.recompute_stats()
        if old_group and old_group.pk != target_group.pk:
            old_group.recompute_stats()
        return suggestion


def find_similar_suggestions(suggestion: Suggestion, limit: int = 5) -> list[dict]:
    """Return top-N semantically similar suggestions using pgvector CosineDistance."""
    if suggestion.embedding is None:
        return []
    qs = (
        Suggestion.objects.exclude(pk=suggestion.pk)
        .exclude(embedding__isnull=True)
        .select_related("theme", "sentiment_analysis")
        .annotate(distance=CosineDistance("embedding", suggestion.embedding))
        .order_by("distance")[:limit]
    )
    results = []
    for item in qs:
        dist = float(item.distance) if item.distance is not None else 1.0
        sim_pct = round(max(0.0, min(100.0, (1.0 - dist) * 100.0)), 1)
        results.append(
            {
                "suggestion": item,
                "distance": round(dist, 4),
                "similarity_pct": sim_pct,
            }
        )
    return results
