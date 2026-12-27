"""French text preprocessing and TF-IDF keyword extraction.

Uses an explicit bundled French stop-word list because scikit-learn's
TfidfVectorizer does NOT support ``stop_words="french"``.
"""

from __future__ import annotations

import re
import unicodedata

from sklearn.feature_extraction.text import TfidfVectorizer

# Explicit bundled French stop-word list (accented + unaccented forms)
FRENCH_STOP_WORDS: frozenset[str] = frozenset(
    {
        "alors", "au", "aucun", "aucune", "aujourd", "aussi", "autre", "autres",
        "aux", "avec", "avoir", "bon", "car", "ce", "cela", "celle", "celles",
        "celui", "ces", "cet", "cette", "ceux", "chaque", "chez", "comme",
        "comment", "dans", "de", "debut", "début", "dedans", "dehors", "dela",
        "delà", "depuis", "des", "devrait", "doit", "doivent", "donc", "dont",
        "dos", "droite", "du", "elle", "elles", "en", "encore", "entre",
        "envers", "est", "et", "etaient", "étaient", "etais", "étais", "etait",
        "était", "etant", "étant", "ete", "été", "etre", "être", "eu", "eut",
        "eux", "fait", "faites", "faut", "fois", "font", "grace", "grâce",
        "haut", "hors", "ici", "il", "ils", "je", "juste", "la", "là", "le",
        "les", "leur", "leurs", "lui", "ma", "maintenant", "mais", "me",
        "meme", "même", "mes", "mien", "mieux", "moins", "mon", "mot", "ne",
        "ni", "nommes", "nos", "notre", "nous", "nouveaux", "nouveau",
        "nouvelle", "nouvelles", "on", "ont", "ou", "où", "oui", "par",
        "parce", "parmi", "pas", "peu", "peut", "peuvent", "plus", "plusieurs",
        "pour", "pourquoi", "pouvoir", "pres", "près", "puis", "qu", "quand",
        "que", "quel", "quelle", "quelles", "quels", "qui", "quoi", "sa",
        "sans", "se", "sera", "serai", "serait", "seront", "ses", "seulement",
        "si", "sien", "son", "sont", "sous", "soyez", "suis", "sur", "ta",
        "tandis", "te", "tel", "telle", "telles", "tels", "tes", "toi", "ton",
        "tous", "tout", "toute", "toutes", "tres", "très", "trop", "tu", "un",
        "une", "unes", "uns", "vers", "vos", "votre", "vous", "vu", "afin",
        "ainsi", "apres", "après", "assez", "avant", "beaucoup", "bien",
        "cependant", "certain", "certaine", "certaines", "certains", "d",
        "l", "m", "n", "s", "t", "c", "j", "y", "a", "à", "ai", "as", "avez",
        "avons", "ca", "ça", "ceci", "cela", "donc", "duree", "durée", "egalement",
        "également", "enfin", "ensuite", "etant", "ex", "exemple", "faire",
        "fais", "faut", "hors", "jusqu", "jusque", "lors", "lorsque", "mal",
        "malgre", "malgré", "mettre", "mis", "moins", "notamment", "parfois",
        "permettre", "permet", "permettant", "plutot", "plutôt", "possible",
        "pouvez", "pouvons", "premier", "premiere", "première", "prendre",
        "proposer", "propose", "proposition", "puisque", "quelque", "quelques",
        "rendre", "selon", "sinon", "soit", "sommes", "souvent", "suivant",
        "suivante", "tellement", "toujours", "trouve", "via", "voici", "voila",
        "voilà", "voir", "vont", "vrai", "vraiment", "veux", "veut", "vouloir",
    }
)

_TOKEN_RE = re.compile(r"[a-zàâäéèêëîïôöùûüçœæ0-9]+", re.IGNORECASE)
_APOSTROPHE_RE = re.compile(r"['’`]")


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def preprocess_text(text: str, remove_stop_words: bool = True) -> str:
    """Lowercase, clean punctuation, and optionally drop French stop words.

    Does NOT mutate any model fields — callers keep ``original_title`` and
    ``original_description`` strictly untouched.
    """
    if not text:
        return ""
    cleaned = _APOSTROPHE_RE.sub(" ", text.lower())
    tokens = _TOKEN_RE.findall(cleaned)
    result: list[str] = []
    for tok in tokens:
        if len(tok) < 2:
            continue
        if tok.isdigit():
            continue
        if remove_stop_words and (tok in FRENCH_STOP_WORDS or strip_accents(tok) in FRENCH_STOP_WORDS):
            continue
        result.append(tok)
    return " ".join(result)


def extract_keywords_tfidf(texts: list[str], top_k: int = 5) -> list[list[str]]:
    """Extract top_k TF-IDF keywords per document using the bundled French stop-word list."""
    if not texts:
        return []
    preprocessed = [preprocess_text(t, remove_stop_words=True) for t in texts]
    if not any(preprocessed):
        return [[] for _ in texts]

    stop_list = sorted(FRENCH_STOP_WORDS)
    vectorizer = TfidfVectorizer(
        stop_words=stop_list,
        ngram_range=(1, 1),
        min_df=1,
        max_features=2000,
        token_pattern=r"(?u)\b[a-zàâäéèêëîïôöùûüçœæ]{3,}\b",
        sublinear_tf=True,
    )
    try:
        matrix = vectorizer.fit_transform(preprocessed)
    except ValueError:
        return [[] for _ in texts]

    feature_names = vectorizer.get_feature_names_out()
    keywords_per_doc: list[list[str]] = []
    for row_idx in range(matrix.shape[0]):
        row = matrix.getrow(row_idx)
        if row.nnz == 0:
            keywords_per_doc.append([])
            continue
        indices = row.indices
        scores = row.data
        ranked = sorted(zip(indices, scores), key=lambda pair: pair[1], reverse=True)
        keywords_per_doc.append([str(feature_names[i]) for i, _ in ranked[:top_k]])
    return keywords_per_doc


def extract_group_keywords(texts: list[str], top_k: int = 6) -> list[str]:
    """Extract recurring corpus-level keywords representing a cluster of suggestions."""
    if not texts:
        return []
    preprocessed = [preprocess_text(t, remove_stop_words=True) for t in texts]
    if not any(preprocessed):
        return []

    stop_list = sorted(FRENCH_STOP_WORDS)
    vectorizer = TfidfVectorizer(
        stop_words=stop_list,
        ngram_range=(1, 2),
        min_df=1,
        max_features=1000,
        token_pattern=r"(?u)\b[a-zàâäéèêëîïôöùûüçœæ]{3,}\b",
        sublinear_tf=True,
    )
    try:
        matrix = vectorizer.fit_transform(preprocessed)
    except ValueError:
        return []

    feature_names = vectorizer.get_feature_names_out()
    scores = matrix.mean(axis=0).A1
    ranked_indices = scores.argsort()[::-1]

    selected: list[str] = []
    for idx in ranked_indices:
        term = str(feature_names[idx])
        if scores[idx] <= 0:
            break
        # Avoid redundant unigram/bigram overlap when possible
        if any(term == existing for existing in selected):
            continue
        selected.append(term)
        if len(selected) >= top_k:
            break
    return selected
