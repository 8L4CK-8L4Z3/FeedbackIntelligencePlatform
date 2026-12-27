"""PostgreSQL French Full-Text Search combined with unaccent and pg_trgm similarity."""

from __future__ import annotations

import re

from django.contrib.postgres.search import (
    SearchQuery,
    SearchRank,
    SearchVector,
    TrigramSimilarity,
)
from django.db.models import F, Q, QuerySet, Value
from django.db.models.functions import Greatest

_ID_RE = re.compile(r"^(?:FB-)?(\d+)$", re.IGNORECASE)


def apply_french_search(queryset: QuerySet, raw_query: str) -> tuple[QuerySet, bool]:
    """Filter and annotate a Suggestion queryset using French FTS + unaccent + pg_trgm.

    Returns ``(queryset, has_search_relevance_order)``.
    """
    query = (raw_query or "").strip()
    if not query:
        return queryset, False

    # Direct suggestion reference code lookup (e.g. FB-042 or 42)
    id_match = _ID_RE.match(query)
    if id_match:
        return queryset.filter(pk=int(id_match.group(1))), False

    search_vector = SearchVector("original_title", weight="A", config="french") + SearchVector(
        "original_description", weight="B", config="french"
    )
    search_query = SearchQuery(query, config="french", search_type="plain")

    qs = queryset.annotate(
        fts_rank=SearchRank(search_vector, search_query),
        trgm_title=TrigramSimilarity("original_title", query),
        trgm_desc=TrigramSimilarity("original_description", query),
        trgm_sim=Greatest(F("trgm_title"), F("trgm_desc")),
        relevance=F("fts_rank") * Value(2.0) + F("trgm_sim"),
    ).filter(
        Q(fts_rank__gt=0.01)
        | Q(trgm_sim__gt=0.12)
        | Q(original_title__unaccent__icontains=query)
        | Q(original_description__unaccent__icontains=query)
        | Q(theme__name__unaccent__icontains=query)
    )
    return qs, True
