"""French sentiment analyzer using ``cmarkea/distilcamembert-base-sentiment``.

Model contract:
- DistilCamemBERT outputs 5 star probabilities: ``1 star`` .. ``5 stars``.
- Aggregated explicitly into 3 classes:
    * 1–2 stars -> NEGATIF (Négatif)
    * 3 stars   -> NEUTRE  (Neutre)
    * 4–5 stars -> POSITIF (Positif)
- ``confidence`` is the summed probability of the winning bucket in [0.0, 1.0].

Supports ``AI_MOCK_MODE=True`` for deterministic offline tests and fast dev runs.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from django.conf import settings

from ai_engine.text_preprocessor import strip_accents

logger = logging.getLogger(__name__)

_PIPELINE: Any = None
_MODEL_NAME_LOADED: str | None = None

POSITIVE_TERMS = {
    "ameliorer", "excellent", "super", "genial", "faciliter", "renforcer",
    "valoriser", "flexibilite", "flexible", "equilibre", "bien-etre", "bien",
    "positif", "efficace", "fluidifier", "optimiser", "developper", "encourager",
    "mentorat", "atelier", "convivial", "innovation", "gratitude", "autonomie",
    "confort", "lumineux", "ecologique", "durable", "formation", "evoluer",
    "remercier", "initiative", "solidaire", "entraide", "qualite", "moderne",
    "rapide", "simplifier", "clair", "transparent", "constructif", "pertinent",
}

NEGATIVE_TERMS = {
    "probleme", "panne", "lent", "lenteur", "bruit", "bruyant", "scintille",
    "scintillent", "stress", "fatigue", "epuisement", "difficile", "manque",
    "insuffisant", "obsolete", "bloque", "blocage", "retard", "inefficace",
    "inutile", "trop", "surcharge", "frustration", "mauvais", "defectueux",
    "inadapte", "chaotique", "desorganise", "perte", "bug", "crash", "erreur",
    "echec", "isol", "isolement", "conflit", "douleur", "inconfortable",
    "froid", "chaleur", "oppressant", "complique", "lourd", "redondant",
    "penible", "absent", "impossible", "coupure", "satur", "engorg",
}


@dataclass(frozen=True)
class SentimentResult:
    label: str  # "POSITIF" | "NEUTRE" | "NEGATIF"
    confidence: float  # [0.0, 1.0]
    raw_probabilities: dict[str, float]
    model_name: str


def _aggregate_star_scores(scores: list[dict[str, Any]]) -> tuple[str, float, dict[str, float]]:
    """Aggregate 5-star DistilCamemBERT probabilities into 3 sentiment buckets."""
    star_probs: dict[int, float] = {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0}
    for entry in scores:
        raw_label = str(entry.get("label", ""))
        prob = float(entry.get("score", 0.0))
        match = re.search(r"([1-5])", raw_label)
        if match:
            star_probs[int(match.group(1))] = prob

    neg_prob = star_probs[1] + star_probs[2]
    neu_prob = star_probs[3]
    pos_prob = star_probs[4] + star_probs[5]

    total = neg_prob + neu_prob + pos_prob
    if total > 0:
        neg_prob /= total
        neu_prob /= total
        pos_prob /= total
    else:
        neg_prob, neu_prob, pos_prob = 0.0, 1.0, 0.0

    buckets = {
        "NEGATIF": round(neg_prob, 4),
        "NEUTRE": round(neu_prob, 4),
        "POSITIF": round(pos_prob, 4),
    }
    winning_label = max(buckets.items(), key=lambda item: item[1])[0]
    confidence = max(0.0, min(1.0, buckets[winning_label]))

    raw = {
        "1_star": round(star_probs[1], 4),
        "2_stars": round(star_probs[2], 4),
        "3_stars": round(star_probs[3], 4),
        "4_stars": round(star_probs[4], 4),
        "5_stars": round(star_probs[5], 4),
        "buckets": buckets,
    }
    return winning_label, confidence, raw


def _mock_analyze(text: str) -> SentimentResult:
    """Deterministic French keyword heuristic for offline tests and mock mode."""
    normalized = strip_accents(text.lower())
    tokens = re.findall(r"[a-z]+", normalized)

    pos_hits = sum(1 for t in tokens if any(t.startswith(p[:6]) and len(p) >= 5 or t == p for p in POSITIVE_TERMS))
    neg_hits = sum(1 for t in tokens if any(t.startswith(n[:6]) and len(n) >= 5 or t == n for n in NEGATIVE_TERMS))

    delta = pos_hits - neg_hits
    if delta >= 2:
        raw_probs = [
            {"label": "1 star", "score": 0.03},
            {"label": "2 stars", "score": 0.05},
            {"label": "3 stars", "score": 0.14},
            {"label": "4 stars", "score": 0.42},
            {"label": "5 stars", "score": 0.36},
        ]
    elif delta == 1:
        raw_probs = [
            {"label": "1 star", "score": 0.05},
            {"label": "2 stars", "score": 0.09},
            {"label": "3 stars", "score": 0.24},
            {"label": "4 stars", "score": 0.38},
            {"label": "5 stars", "score": 0.24},
        ]
    elif delta <= -2:
        raw_probs = [
            {"label": "1 star", "score": 0.39},
            {"label": "2 stars", "score": 0.37},
            {"label": "3 stars", "score": 0.14},
            {"label": "4 stars", "score": 0.07},
            {"label": "5 stars", "score": 0.03},
        ]
    elif delta == -1:
        raw_probs = [
            {"label": "1 star", "score": 0.22},
            {"label": "2 stars", "score": 0.36},
            {"label": "3 stars", "score": 0.25},
            {"label": "4 stars", "score": 0.12},
            {"label": "5 stars", "score": 0.05},
        ]
    else:
        raw_probs = [
            {"label": "1 star", "score": 0.08},
            {"label": "2 stars", "score": 0.14},
            {"label": "3 stars", "score": 0.54},
            {"label": "4 stars", "score": 0.16},
            {"label": "5 stars", "score": 0.08},
        ]

    label, confidence, raw = _aggregate_star_scores(raw_probs)
    model_name = f"{getattr(settings, 'AI_SENTIMENT_MODEL', 'cmarkea/distilcamembert-base-sentiment')} (mode simulation)"
    return SentimentResult(label=label, confidence=confidence, raw_probabilities=raw, model_name=model_name)


def _get_pipeline() -> Any:
    """Lazy-load DistilCamemBERT sentiment pipeline once per process (CPU only)."""
    global _PIPELINE, _MODEL_NAME_LOADED
    model_name = getattr(settings, "AI_SENTIMENT_MODEL", "cmarkea/distilcamembert-base-sentiment")
    if _PIPELINE is None or model_name != _MODEL_NAME_LOADED:
        from transformers import pipeline

        logger.info("Chargement du modèle de sentiment '%s' (CPU)...", model_name)
        _PIPELINE = pipeline(
            "text-classification",
            model=model_name,
            tokenizer=model_name,
            top_k=None,
            device=-1,
            truncation=True,
            max_length=512,
        )
        _MODEL_NAME_LOADED = model_name
    return _PIPELINE


def analyze_sentiment(text: str) -> SentimentResult:
    """Classify French feedback text into POSITIF, NEUTRE, or NEGATIF."""
    cleaned = (text or "").strip()
    if not cleaned:
        return SentimentResult(
            label="NEUTRE",
            confidence=1.0,
            raw_probabilities={
                "1_star": 0.0,
                "2_stars": 0.0,
                "3_stars": 1.0,
                "4_stars": 0.0,
                "5_stars": 0.0,
                "buckets": {"NEGATIF": 0.0, "NEUTRE": 1.0, "POSITIF": 0.0},
            },
            model_name=getattr(settings, "AI_SENTIMENT_MODEL", "cmarkea/distilcamembert-base-sentiment"),
        )

    if getattr(settings, "AI_MOCK_MODE", False):
        return _mock_analyze(cleaned)

    model_name = getattr(settings, "AI_SENTIMENT_MODEL", "cmarkea/distilcamembert-base-sentiment")
    pipe = _get_pipeline()
    output = pipe(cleaned[:1500])
    # transformers returns list[list[dict]] when top_k=None
    scores = output[0] if output and isinstance(output[0], list) else output
    label, confidence, raw = _aggregate_star_scores(scores)
    return SentimentResult(
        label=label,
        confidence=confidence,
        raw_probabilities=raw,
        model_name=model_name,
    )
