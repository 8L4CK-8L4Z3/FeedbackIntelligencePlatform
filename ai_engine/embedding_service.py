"""Multilingual embedding service using ``intfloat/multilingual-e5-small`` (384 dims).

Model contract:
- Prepend ``"passage: "`` when encoding suggestions for storage and clustering.
- Prepend ``"query: "`` when encoding search queries.
- Output vectors are L2-normalized floats of length 384.

Supports ``AI_MOCK_MODE=True`` using deterministic token/bigram hash vectors so
similar French texts achieve high cosine similarity completely offline.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

import numpy as np
from django.conf import settings

from ai_engine.text_preprocessor import preprocess_text, strip_accents

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384
_MODEL: Any = None
_MODEL_NAME_LOADED: str | None = None


def _hash_to_index_and_sign(token: str) -> tuple[int, float]:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest, "big")
    idx = val % EMBEDDING_DIM
    sign = 1.0 if ((val >> 16) & 1) == 0 else -1.0
    return idx, sign


_CONCEPT_AXES: dict[str, tuple[str, ...]] = {
    "teletravail": ("teletravail", "hybride", "distance", "domicile", "horaire", "flexible", "deconnexion", "temps partiel", "conge", "deep work"),
    "acoustique": ("bruit", "acoustique", "insonor", "casque", "antibruit", "open space", "phone box", "silenc", "calme"),
    "locaux": ("eclairage", "neon", "led", "climatisation", "chaleur", "froid", "velo", "parking", "plante", "recycl", "compost", "signaletique", "salle"),
    "materiel_it": ("ecran", "scintill", "ordinateur", "portable", "lent", "wi-fi", "wifi", "reseau", "coupure", "sso", "authentification", "ticket", "whiteboard", "logiciel", "chargeur"),
    "formation": ("mentorat", "mentor", "parrainage", "onboarding", "formation", "auto-formation", "certification", "atelier", "anglais", "langue", "apprentissage", "competence"),
    "reunions": ("reunion", "ordre du jour", "compte rendu", "asynchrone", "45 minute", "mercredi", "recurrent", "micro", "participant", "animateur"),
    "communication": ("newsletter", "bulletin", "digest", "roadmap", "feuille de route", "transparence", "intranet", "town hall", "pleniere", "glossaire", "acronyme", "maintenance", "annonc"),
    "collaboration": ("inter-equipe", "co-conception", "repertoire", "annuaire", "documentaire", "arborescence", "immersion", "retrospective", "silo", "template", "pair", "dependance"),
    "bien_etre": ("meditation", "stress", "ergonomi", "fruit", "cafe", "convivial", "sport", "sante", "burn-out", "epuisement", "dejeuner", "lecture", "solidaire"),
    "processus": ("validation", "note de frais", "achat", "checklist", "demande", "formulaire", "procedure", "obsolete", "signature", "contrat", "boite a idee"),
    "innovation": ("hackathon", "ia generative", "prototype", "startup", "concours", "veille", "sandbox", "echec", "design thinking", "experiment"),
}


def _mock_embed(text: str) -> list[float]:
    """Deterministic 384-dim L2-normalized embedding preserving semantic clusters."""
    cleaned = preprocess_text(text, remove_stop_words=True)
    normalized = strip_accents(cleaned)
    tokens = normalized.split()

    vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    if not tokens:
        vec[0] = 1.0
        return vec.tolist()

    # Concept axes produce realistic high cosine similarity for semantically related feedback
    for concept, keywords in _CONCEPT_AXES.items():
        hits = sum(1 for kw in keywords if kw in normalized)
        if hits > 0:
            c_idx, c_sign = _hash_to_index_and_sign(f"concept:{concept}")
            vec[c_idx] += (4.5 + min(hits, 3) * 1.2) * c_sign
            # Spread across 3 deterministic dims for stability
            for sub in range(1, 3):
                sc_idx, sc_sign = _hash_to_index_and_sign(f"concept:{concept}:{sub}")
                vec[sc_idx] += 3.0 * sc_sign

    for tok in tokens:
        # Stem-like prefix boosts similarity for French plurals/conjugations
        stem = tok[:5] if len(tok) > 5 else tok
        idx, sign = _hash_to_index_and_sign(f"tok:{tok}")
        vec[idx] += 0.8 * sign
        s_idx, s_sign = _hash_to_index_and_sign(f"stem:{stem}")
        vec[s_idx] += 1.2 * s_sign
        # Character 4-grams capture typos and accents
        for i in range(max(0, len(tok) - 3)):
            ng = tok[i : i + 4]
            n_idx, n_sign = _hash_to_index_and_sign(f"ng:{ng}")
            vec[n_idx] += 0.15 * n_sign

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    else:
        vec[0] = 1.0
    return [float(x) for x in vec]


def _get_model() -> Any:
    global _MODEL, _MODEL_NAME_LOADED
    model_name = getattr(settings, "AI_EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
    if _MODEL is None or model_name != _MODEL_NAME_LOADED:
        from sentence_transformers import SentenceTransformer

        logger.info("Chargement du modèle d'embeddings '%s' (CPU)...", model_name)
        _MODEL = SentenceTransformer(model_name, device="cpu")
        _MODEL_NAME_LOADED = model_name
    return _MODEL


def embed_passage(text: str) -> list[float]:
    """Encode a suggestion/document using the required ``passage: `` prefix."""
    payload = f"passage: {(text or '').strip()}"
    if getattr(settings, "AI_MOCK_MODE", False):
        return _mock_embed(text or "")
    model = _get_model()
    vec = model.encode(payload, normalize_embeddings=True)
    return [float(x) for x in vec]


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Batch-encode multiple suggestions using the required ``passage: `` prefix."""
    if not texts:
        return []
    if getattr(settings, "AI_MOCK_MODE", False):
        return [_mock_embed(t or "") for t in texts]
    model = _get_model()
    payloads = [f"passage: {(t or '').strip()}" for t in texts]
    vecs = model.encode(payloads, normalize_embeddings=True, batch_size=32)
    return [[float(x) for x in row] for row in vecs]


def embed_query(query: str) -> list[float]:
    """Encode a search query using the required ``query: `` prefix."""
    payload = f"query: {(query or '').strip()}"
    if getattr(settings, "AI_MOCK_MODE", False):
        return _mock_embed(query or "")
    model = _get_model()
    vec = model.encode(payload, normalize_embeddings=True)
    return [float(x) for x in vec]
