"""Transparent weighted priority scoring engine.

Formula:
    Priority Score = (w_v * V_norm) + (w_a * A_norm) + (w_t * T_norm)

Normalization (0-100, division-by-zero safe):
    norm(x) = ((x - min) / (max - min)) * 100  if max > min
            = 0.0                              if max == min and x == 0
            = 100.0                            if max == min and x > 0

Age (A):
    - Unresolved (Reçu, Étudié, Retenu): days since created_at
    - Completed (Réalisé): frozen at (implemented_at - created_at)

Zero-vote guarantee:
    - 0-vote suggestions receive V_norm = 0.0, keep a valid score from age and
      theme frequency, stay visible, and remain included in rankings.
"""

from __future__ import annotations

from collections import Counter

from django.db import transaction
from django.utils import timezone

from apps.feedback.models import PriorityCalculation, PriorityConfig, Suggestion


def normalize_value(x: float, min_val: float, max_val: float) -> float:
    """Division-by-zero safe min-max normalization into [0.0, 100.0]."""
    if max_val > min_val:
        return max(0.0, min(100.0, ((x - min_val) / (max_val - min_val)) * 100.0))
    if x == 0:
        return 0.0
    return 100.0


def score_to_priority_level(score: float) -> str:
    if score >= 75.0:
        return Suggestion.PriorityLevel.CRITIQUE
    if score >= 50.0:
        return Suggestion.PriorityLevel.ELEVEE
    if score >= 25.0:
        return Suggestion.PriorityLevel.MOYENNE
    return Suggestion.PriorityLevel.FAIBLE


def _compute_age_days(suggestion: Suggestion, now) -> tuple[float, bool]:
    if suggestion.status == Suggestion.Status.REALISE and suggestion.implemented_at:
        delta = suggestion.implemented_at - suggestion.created_at
        return max(0.0, delta.total_seconds() / 86400.0), True
    delta = now - suggestion.created_at
    return max(0.0, delta.total_seconds() / 86400.0), False


def recalculate_all_priorities() -> int:
    """Recompute and persist priority scores and breakdowns for every suggestion."""
    config = PriorityConfig.get_solo()
    w_v = float(config.vote_weight)
    w_a = float(config.age_weight)
    w_t = float(config.theme_weight)

    suggestions = list(Suggestion.objects.select_related("theme").all())
    if not suggestions:
        return 0

    now = timezone.now()
    theme_counts = Counter(s.theme_id for s in suggestions)

    raw_rows: list[tuple[Suggestion, int, float, int, bool]] = []
    for s in suggestions:
        age_days, is_frozen = _compute_age_days(s, now)
        raw_rows.append((s, int(s.vote_count), age_days, int(theme_counts[s.theme_id]), is_frozen))

    votes_list = [r[1] for r in raw_rows]
    ages_list = [r[2] for r in raw_rows]
    themes_list = [r[3] for r in raw_rows]

    min_v, max_v = min(votes_list), max(votes_list)
    min_a, max_a = min(ages_list), max(ages_list)
    min_t, max_t = min(themes_list), max(themes_list)

    with transaction.atomic():
        for s, raw_votes, raw_age, raw_theme_freq, is_frozen in raw_rows:
            norm_v = 0.0 if raw_votes == 0 else normalize_value(float(raw_votes), float(min_v), float(max_v))
            norm_a = normalize_value(raw_age, min_a, max_a)
            norm_t = normalize_value(float(raw_theme_freq), float(min_t), float(max_t))

            weighted_v = w_v * norm_v
            weighted_a = w_a * norm_a
            weighted_t = w_t * norm_t
            total_score = round(max(0.0, min(100.0, weighted_v + weighted_a + weighted_t)), 2)
            level = score_to_priority_level(total_score)

            PriorityCalculation.objects.update_or_create(
                suggestion=s,
                defaults={
                    "raw_votes": raw_votes,
                    "raw_age_days": round(raw_age, 2),
                    "raw_theme_frequency": raw_theme_freq,
                    "norm_votes": round(norm_v, 2),
                    "norm_age": round(norm_a, 2),
                    "norm_theme": round(norm_t, 2),
                    "vote_weight": w_v,
                    "age_weight": w_a,
                    "theme_weight": w_t,
                    "weighted_votes": round(weighted_v, 2),
                    "weighted_age": round(weighted_a, 2),
                    "weighted_theme": round(weighted_t, 2),
                    "total_score": total_score,
                    "priority_level": level,
                    "is_completed_frozen": is_frozen,
                    "calculated_at": now,
                },
            )
            Suggestion.objects.filter(pk=s.pk).update(
                priority_score=total_score,
                priority_level=level,
            )

    return len(suggestions)
