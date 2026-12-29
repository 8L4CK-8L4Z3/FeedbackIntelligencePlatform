# Documentation Technique & API — Feedback Intelligence Platform (PulseRH)

Ce document décrit l'ensemble des **endpoints HTTP / HTMX / JSON**, les **contrats d'exportation**, les **tâches asynchrones Celery**, les **interfaces Python du moteur IA (`ai_engine/`)** et le **schéma PostgreSQL / `pgvector`**.

---

## 1. Architecture & Conventions HTTP

- **Framework :** Django 5+ (sans DRF), `django-htmx`, `JsonResponse` pour l'API Chart.js.
- **Authentification :** Session Django (`sessionid` cookie). Toute route protégée redirige les visiteurs non authentifiés vers `/login/?next=<url>` (`302`).
- **Protection CSRF :** Obligatoire sur toutes les requêtes `POST`. Le template [base.html](../templates/base.html) injecte automatiquement :
  ```html
  <body hx-headers='{"X-CSRFToken": "{{ csrf_token }}"}'>
  ```
  Pour un appel `curl` externe, transmettez le cookie `csrftoken` et l'en-tête `X-CSRFToken`.
- **En-tête HTMX :** Quand `HX-Request: true` est présent (`request.htmx`), les vues compatibles renvoient uniquement le fragment HTML partiel correspondant.
- **Notifications Toast (`HX-Trigger`) :** Les actions HTMX (ex. vote) renvoient un en-tête JSON capté par Alpine.js (`@show-toast.window`) :
  ```json
  {
    "show-toast": {
      "message": "Votre vote pour FB-101 a bien été pris en compte.",
      "level": "success"
    }
  }
  ```
  Valeurs de `level` : `"success"`, `"error"`, `"warning"`, `"info"`.
- **Codes HTTP :**
  - `200 OK` : Rendu HTML / fragment HTMX / JSON / export binaire.
  - `302 Found` : Redirection après formulaire `POST` standard ou authentification requise.
  - `403 Forbidden` : Rôle insuffisant (page HTML française [403.html](../templates/403.html)).
  - `404 Not Found` : Ressource inexistante ([404.html](../templates/404.html)).
  - `409 Conflict` : Vote en double refusé (compteur inchangé).

### Matrice des rôles (RBAC)

| Rôle (`User.role`) | Libellé UI | Niveau d'accès |
|--------------------|------------|----------------|
| `EMPLOYEE` | `Employé` | Consultation, recherche, soumission, vote unique, suivi des réalisations |
| `HR_MANAGER` | `Responsable RH` | Tout Employé + inspection IA brute, transitions de statut, gestion des groupes, rapports & exports |
| `ADMIN` | `Administrateur` | Tout Responsable RH + `/administration/` (utilisateurs/rôles, thèmes, pondérations, seuil IA) + `/django-admin/` |

---

## 2. Référence complète des endpoints (31 routes + Django Admin)

### 2.1 Authentification & Administration (`apps/accounts/urls.py`)

| Méthode | Chemin | Nom Django | Rôle requis | Description |
|---------|--------|------------|-------------|-------------|
| `GET`, `POST` | `/login/` | `accounts:login` | Public | Connexion par session (`username`, `password`, champ optionnel `next`). Redirige RH/Admin vers `/` et Employé vers `/suggestions/`. Le panneau *Pré-remplir en un clic* est affiché uniquement si `DEMO_MODE=True` (`False` par défaut). |
| `POST` | `/logout/` | `accounts:logout` | Authentifié | Déconnecte la session active et redirige vers `/login/`. |
| `GET`, `POST` | `/mot-de-passe/` | `accounts:password_change` | Authentifié | Modification du mot de passe de l'utilisateur connecté (`PasswordChangeForm` + `update_session_auth_hash`). |
| `GET`, `POST` | `/comptes/nouveau/` | `accounts:create_account` | `HR_MANAGER`, `ADMIN` | Création d'un compte (`AccountCreationForm`). RH : `EMPLOYEE` uniquement ; Admin : `EMPLOYEE` ou `HR_MANAGER` (jamais `ADMIN`). Matricule généré automatiquement si vide. |
| `GET`, `POST` | `/importer/<str:kind>/` | `accounts:import_file` | `HR_MANAGER`, `ADMIN` | Import atomique CSV UTF-8 / Excel `.xlsx` (`kind`: `comptes` ou `suggestions`). Limites : 100 lignes, 24 colonnes, 2 Mo (12 Mo décompressé), rejet macros/XXE/formules. `Cache-Control: no-store` pour l'affichage unique des mots de passe générés. |
| `GET` | `/importer/<str:kind>/modele.<str:fmt>` | `accounts:import_template` | `HR_MANAGER`, `ADMIN` | Téléchargement des modèles (`fmt`: `csv` UTF-8 BOM ou `xlsx`). |
| `GET` | `/administration/` | `accounts:administration` | `ADMIN` | Tableau d'administration : configuration IA/priorités, thèmes et utilisateurs. |
| `POST` | `/administration/utilisateurs/<int:user_id>/role/` | `accounts:update_user_role` | `ADMIN` | Modifie le rôle (`ADMIN`, `HR_MANAGER`, `EMPLOYEE`), le département et `is_active` d'un utilisateur. |
| `POST` | `/administration/themes/nouveau/` | `accounts:create_theme` | `ADMIN` | Crée un nouveau thème (`name`, `description`, `color`, `is_active`). |
| `POST` | `/administration/themes/<int:theme_id>/modifier/` | `accounts:update_theme` | `ADMIN` | Met à jour un thème existant. |
| `POST` | `/administration/themes/<int:theme_id>/toggle/` | `accounts:toggle_theme` | `ADMIN` | Active ou désactive un thème (`is_active`). |
| `POST` | `/administration/config/` | `accounts:update_priority_config` | `ADMIN` | Met à jour `PriorityConfig` (`vote_weight`, `age_weight`, `theme_weight`, `similarity_threshold`). Valide `w_v + w_a + w_t == 1.00` et déclenche `recalculate_priorities_task.delay()` via `transaction.on_commit`. |
| `GET`, `POST` | `/django-admin/` | `admin:index` | Staff / Superuser | Interface d'administration Django native (`UserAdmin` restreint ajout/modification/suppression aux seuls comptes `is_admin`). |
| `GET` | `/favicon.ico` | — | Public | Redirection permanente (`301`) vers `/static/images/favicon.ico` afin d'éviter tout `404` navigateur. |

---

### 2.2 Suggestions, Votes, Sentiments, Priorités & Groupes (`apps/feedback/urls.py`)

| Méthode | Chemin | Nom Django | Rôle requis | Description |
|---------|--------|------------|-------------|-------------|
| `GET` | `/suggestions/` | `feedback:list` | Authentifié | Liste paginée (20/page) avec recherche française FTS + `unaccent` + `pg_trgm`, filtres et tri. Renvoie `partials/suggestions_table.html` si `HX-Request: true`. |
| `GET`, `POST` | `/suggestions/nouvelle/` | `feedback:create` | Authentifié | Création d'une suggestion (`original_title`, `theme`, `original_description`, `is_anonymous`). Crée la ligne initiale `StatusHistory` et planifie `analyze_suggestion_task.delay()` après commit. |
| `GET` | `/suggestions/<int:pk>/` | `feedback:detail` | Authentifié | Fiche détaillée : texte original immuable, anonymat selon le rôle, sentiment IA + disclaimer, ventilation `PriorityCalculation`, chronologie `StatusHistory`, Top 5 **Suggestions similaires** (`pgvector`). |
| `POST` | `/suggestions/<int:pk>/vote/` | `feedback:vote` | Authentifié | Enregistre **un vote unique** de façon atomique (`select_for_update` + `F("vote_count") + 1` + `UniqueConstraint`). Renvoie `200` (bouton mis à jour) ou `409` (doublon refusé). |
| `POST` | `/suggestions/<int:pk>/statut/` | `feedback:change_status` | `HR_MANAGER`, `ADMIN` | Transition de statut (`new_status`: `RECU`/`ETUDIE`/`RETENU`/`REALISE`, `comment` optionnel, `next` optionnel). Met à jour les jalons et ajoute un `StatusHistory` immuable. |
| `POST` | `/suggestions/<int:pk>/groupe/` | `feedback:move_group` | `HR_MANAGER`, `ADMIN` | Déplace une suggestion vers un groupe existant (`target_group_id`) ou la détache dans un nouveau groupe (`target_group_id=""`, `new_group_name` optionnel). Verrouille `is_manual_override=True`. |
| `GET` | `/priorites/` | `feedback:priorities` | Authentifié | Classement prioritaire paginé (25/page). Filtres : `level` (`CRITIQUE`/`ELEVEE`/`MOYENNE`/`FAIBLE`), `include_completed` (`1` ou `0`), `page`. |
| `GET` | `/sentiments/` | `feedback:sentiments` | Authentifié | Vue globale des analyses de sentiment IA. Filtres : `label` (`POSITIF`/`NEUTRE`/`NEGATIF`), `theme` (ID), `page`. Les probabilités agrégées ne sont affichées qu'aux RH/Admin. |
| `GET` | `/groupes/` | `feedback:groups` | Authentifié | Vue Bento des groupes intelligents, suggestions non regroupées et 20 dernières entrées `GroupMergeHistory`. |
| `POST` | `/groupes/fusionner/` | `feedback:merge_groups` | `HR_MANAGER`, `ADMIN` | Fusion atomique d'un ou plusieurs groupes sources (`source_group_ids`, liste) dans `target_group_id`. Conserve 100 % des textes, dates et votes, verrouille `is_manual_override=True`, journalise `GroupMergeHistory`. |
| `POST` | `/groupes/recalculer/` | `feedback:recluster` | `HR_MANAGER`, `ADMIN` | Déclenche `recluster_suggestions_task.delay()` via `transaction.on_commit`. Ne modifie jamais les groupes/suggestions avec `is_manual_override=True`. |
| `POST` | `/groupes/<int:group_id>/renommer/` | `feedback:rename_group` | `HR_MANAGER`, `ADMIN` | Renomme un groupe (`name`) et le marque `is_manual_override=True`. |

#### Paramètres de requête `GET /suggestions/`

| Paramètre | Type | Valeurs / Format | Effet |
|-----------|------|------------------|-------|
| `q` | `str` | Texte libre ou `FB-042` / `42` | Recherche directe par ID ou Postgres FTS français + `unaccent` + `TrigramSimilarity > 0.12` |
| `theme` | `int` | ID d'un thème | Filtre par thème |
| `status` | `str` | `RECU`, `ETUDIE`, `RETENU`, `REALISE` | Filtre par statut |
| `sentiment` | `str` | `POSITIF`, `NEUTRE`, `NEGATIF` | Filtre par sentiment IA |
| `priority` | `str` | `CRITIQUE`, `ELEVEE`, `MOYENNE`, `FAIBLE` | Filtre par niveau de priorité |
| `date_from` | `date` | `YYYY-MM-DD` | Date minimale (`created_at__date__gte`) |
| `date_to` | `date` | `YYYY-MM-DD` | Date maximale (`created_at__date__lte`) |
| `zero_votes` | `str` | `1` | Affiche uniquement les suggestions à `0` vote |
| `sort` | `str` | `priority_desc`, `priority_asc`, `votes_desc`, `votes_asc`, `date_desc`, `date_asc`, `title_asc` | Ordre de tri (défaut : pertinence si recherche active, sinon `priority_desc`) |
| `page` | `int` | `>= 1` | Page de pagination (20 résultats/page) |

#### Contrat HTMX de vote : `POST /suggestions/<pk>/vote/`

- **Champs POST optionnels :** `size` (`"sm"` par défaut ou `"lg"`).
- **Succès (`200 OK`) :**
  - Corps HTML : `<button ...><span ...>check</span><span>5</span></button>` (swap `outerHTML`).
  - En-tête : `HX-Trigger: {"show-toast": {"message": "Votre vote pour FB-101 a bien été pris en compte.", "level": "success"}}`.
- **Doublon (`409 Conflict`) :**
  - Corps HTML : bouton inchangé en état `check` avec compteur identique.
  - En-tête : `HX-Trigger: {"show-toast": {"message": "Vote refusé : vous avez déjà voté pour FB-101.", "level": "error"}}`.
  - Le listener global `htmx:responseError` dans [base.html](../templates/base.html) déclenche l'animation CSS `.animate-shake`.

---

### 2.3 Analytique & Suivi des réalisations (`apps/analytics/urls.py`)

| Méthode | Chemin | Nom Django | Rôle requis | Format | Description |
|---------|--------|------------|-------------|--------|-------------|
| `GET` | `/` | `analytics:dashboard` | Authentifié | HTML | Tableau de bord principal avec KPI dynamiques, raccourcis statuts, Top 5 thèmes, priorités en cours et 6 graphiques Chart.js. |
| `GET` | `/analytics/api/charts/` | `analytics:charts_api` | Authentifié | `application/json` | Endpoint JSON alimentant dynamiquement les 6 graphiques Chart.js depuis PostgreSQL. |
| `GET` | `/realisations/` | `analytics:realizations` | Authentifié | HTML | Délais moyens globaux et par thème (`Reçu → Étudié`, `Étudié → Retenu`, `Retenu → Réalisé`, `Global Reçu → Réalisé`) + tableau workflow 4 colonnes. |

#### Schéma JSON : `GET /analytics/api/charts/`

```json
{
  "sentiment_distribution": {
    "labels": ["Positif", "Neutre", "Négatif"],
    "codes": ["POSITIF", "NEUTRE", "NEGATIF"],
    "values": [86, 3, 11]
  },
  "suggestions_by_theme": {
    "labels": ["Bien-être au travail", "Collaboration", "..."],
    "ids": [1, 2, "..."],
    "colors": ["#EC4899", "#14B8A6", "..."],
    "values": [10, 10, "..."]
  },
  "monthly_evolution": {
    "labels": ["Jan 26", "Fév 26", "...", "Déc 26"],
    "values": [7, 9, "...", 11]
  },
  "status_distribution": {
    "labels": ["Reçu", "Étudié", "Retenu", "Réalisé"],
    "codes": ["RECU", "ETUDIE", "RETENU", "REALISE"],
    "values": [25, 25, 25, 25]
  },
  "priority_distribution": {
    "labels": ["Critique", "Élevée", "Moyenne", "Faible"],
    "codes": ["CRITIQUE", "ELEVEE", "MOYENNE", "FAIBLE"],
    "values": [23, 43, 34, 0]
  },
  "processing_delay_by_theme": {
    "labels": ["Communication interne", "Processus internes", "..."],
    "ids": [3, 9, "..."],
    "colors": ["#6366F1", "#64748B", "..."],
    "values": [49.0, 47.3, "..."]
  }
}
```

*Notes :* `processing_delay_by_theme` inclut uniquement les thèmes ayant au moins une suggestion au statut `REALISE` avec `implemented_at` renseigné. Les champs additifs `codes`, `ids` et `colors` alimentent les couleurs par thème et le filtrage interactif au clic vers `/suggestions/?...`.

---

### 2.4 Rapports & Exportations (`apps/reporting/urls.py`)

Toutes les routes ci-dessous sont restreintes aux rôles `HR_MANAGER` et `ADMIN` (`@hr_or_admin_required`). Elles acceptent les **mêmes filtres query string** via `filter_suggestions()` :

- `date_from` (`YYYY-MM-DD`)
- `date_to` (`YYYY-MM-DD`)
- `theme` (paramètre répétable : `?theme=1&theme=3`)
- `status` (`RECU`, `ETUDIE`, `RETENU`, `REALISE`)
- `sentiment` (`POSITIF`, `NEUTRE`, `NEGATIF`)

| Méthode | Chemin | Nom Django | Content-Type / Réponse | Détails |
|---------|--------|------------|------------------------|---------|
| `GET` | `/rapports/` | `reporting:index` | HTML / fragment HTMX | Interface de filtrage, prévisualisation (`partials/report_preview.html` si `HX-Request: true`), comparaison par thème et historique `Report`. |
| `GET` | `/rapports/export/csv/` | `reporting:export_csv` | `text/csv; charset=utf-8` | Export **UTF-8 avec BOM** (`\ufeff`, séparateur `;`) compatible Excel, protégé contre l'injection de formules (`'`, pour `=`, `+`, `-`, `@`). Crée une trace `Report(export_format="CSV")`. |
| `GET` | `/rapports/export/excel/` | `reporting:export_excel` | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` | Classeur `openpyxl` avec 2 feuilles : **`Synthèse KPI`** et **`Suggestions filtrées`** (toutes les cellules de type formule sont forcées en texte `data_type="s"`). Crée une trace `Report(export_format="XLSX")`. |
| `GET` | `/rapports/export/pdf/` | `reporting:export_pdf` | `application/pdf` | Rapport exécutif `WeasyPrint` (2 pages A4 propres : page 1 KPI + anneau sentiments + barres statuts/délais `matplotlib` avec étiquettes directes ; page 2 tableau des délais + Top 20 priorités). Crée une trace `Report(export_format="PDF")`. |

Exemple avec session authentifiée (fichier `cookies.txt`) :

```bash
curl -b cookies.txt -OJ "http://127.0.0.1:8000/rapports/export/pdf/?status=RETENU&sentiment=POSITIF"
```

---

## 3. Tâches asynchrones Celery (`apps/feedback/tasks.py`)

**Règle absolue de sûreté transactionnelle :** chaque appel `.delay(...)` est encapsulé dans `transaction.on_commit(lambda: ...)` pour éviter les courses `DoesNotExist` avant le commit PostgreSQL.

| Tâche Celery | Déclencheurs | Action |
|--------------|--------------|--------|
| `analyze_suggestion_task(suggestion_id)` | Création d'une suggestion (`create_suggestion(..., imported_by=None)`) | Délègue à `analyze_batch([suggestion_id])` : prétraitement français, mots-clés TF-IDF, embedding `"passage: "` (384 dim.), sentiment `DistilCamemBERT`, puis `recalculate_all_priorities()`. |
| `analyze_import_task(suggestion_ids)` | Import CSV/Excel (`create_suggestion(..., imported_by=user)`) | Exécute `analyze_batch(suggestion_ids)` : ajuste TF-IDF et rafraîchit les priorités **une seule fois** pour tout le lot importé. |
| `recalculate_priorities_task()` | Vote, changement de statut, modification de `PriorityConfig` | Recalcule `PriorityCalculation` et les champs dénormalisés `priority_score` / `priority_level` pour toutes les suggestions. |
| `recluster_suggestions_task(similarity_threshold=None)` | Bouton *Relancer le regroupement IA* | Exécute `AgglomerativeClustering` cosinus sur les suggestions non verrouillées (`is_manual_override=False`). |

En mode local sans Redis (`CELERY_TASK_ALWAYS_EAGER=True`), [settings.py](../config/settings.py) configure automatiquement `CELERY_TASK_STORE_EAGER_RESULT = False` et un broker/backend mémoire afin d'exécuter les tâches instantanément sans tenter de connexion Redis. En mode Docker Compose (`CELERY_TASK_ALWAYS_EAGER=False`), le service `worker` (`--concurrency=1`) consomme les tâches depuis `redis://redis:6379/0`.

---

## 4. Interfaces Python du moteur IA (`ai_engine/`)

| Module | Fonctions principales | Contrat technique |
|--------|-----------------------|-------------------|
| [text_preprocessor.py](../ai_engine/text_preprocessor.py) | `preprocess_text(text)`, `extract_keywords_tfidf(texts, top_k=5)`, `extract_group_keywords(texts, top_k=6)`, `strip_accents(text)` | Utilise la liste explicite `FRENCH_STOP_WORDS` (ne passe jamais `stop_words="french"` à scikit-learn). |
| [sentiment_analyzer.py](../ai_engine/sentiment_analyzer.py) | `analyze_sentiment(text) -> SentimentResult` | Modèle `cmarkea/distilcamembert-base-sentiment` (singleton paresseux CPU ; requiert `sentencepiece` et `protobuf`). Agrège les 5 étoiles en `1–2★ → NEGATIF`, `3★ → NEUTRE`, `4–5★ → POSITIF`. `confidence` = probabilité cumulée de la classe gagnante `[0.0, 1.0]`. Supporte `AI_MOCK_MODE=True`. |
| [embedding_service.py](../ai_engine/embedding_service.py) | `embed_passage(text)`, `embed_passages(texts)`, `embed_query(query)` | Modèle `intfloat/multilingual-e5-small` (384 dim., L2-normalisé, CPU). Préfixe obligatoire `"passage: "` pour le stockage/clustering et `"query: "` pour la recherche. Supporte `AI_MOCK_MODE=True`. Note : les embeddings E5 réels se concentrent dans un cône cosinus `[0.785 – 0.945]` (seuil conseillé `0.86–0.88` en vrai mode IA, `0.72` en mode simulation). |
| [clustering_service.py](../ai_engine/clustering_service.py) | `run_semantic_clustering(similarity_threshold=None)`, `merge_groups(source_group_ids, target_group_id, merged_by)`, `move_suggestion_to_group(suggestion_id, target_group_id, user, new_group_name=None)`, `find_similar_suggestions(suggestion, limit=5)` | `AgglomerativeClustering(metric="cosine", linkage="average")`. Protège strictement `is_manual_override=True`. `find_similar_suggestions` utilise `pgvector.django.CosineDistance`. |
| [priority_engine.py](../ai_engine/priority_engine.py) | `normalize_value(x, min_val, max_val)`, `score_to_priority_level(score)`, `recalculate_all_priorities()` | Formule `(w_v * V_norm) + (w_a * A_norm) + (w_t * T_norm)` dans `[0, 100]`. Sécurité division par zéro (`0` si `max==min` et `x==0`, `100` si `x>0`). Ancienneté figée à `implemented_at - created_at` pour `REALISE`. Niveaux : `Critique` (75–100), `Élevée` (50–74,99), `Moyenne` (25–49,99), `Faible` (0–24,99). |

---

## 5. Schéma PostgreSQL, Extensions & Contraintes

- **Extensions activées (`feedback.0001_enable_extensions`) :** `vector` (1.0.0), `unaccent` (1.1), `pg_trgm` (1.6).
- **Modèles principaux :**
  - `accounts.User` : `role`, `employee_code` (unique), `department`.
  - `feedback.Theme` : `name` (unique), `slug`, `color`, `is_active`.
  - `feedback.Suggestion` : `original_title` & `original_description` (**immuables** après création — lève `ValueError` si modifiés), `embedding` (`VectorField(dimensions=384)` + index HNSW `suggestion_embedding_hnsw`), champs dénormalisés indexés (`vote_count`, `priority_score`, `priority_level`, `status`), jalons (`studied_at`, `accepted_at`, `implemented_at`), `is_anonymous`, `is_manual_override`.
  - `feedback.Vote` : contrainte unique DB `unique_vote_per_user_suggestion` sur `(suggestion, user)`.
  - `feedback.SuggestionGroup` & `feedback.GroupMergeHistory` : statistiques agrégées + journal d'audit des fusions/déplacements.
  - `feedback.StatusHistory` : journal chronologique immuable des transitions de statut.
  - `feedback.SentimentAnalysis` : relation 1–1 avec `Suggestion`, label, confiance et probabilités brutes.
  - `feedback.PriorityConfig` (singleton `pk=1`, somme des poids = `1.00`) & `feedback.PriorityCalculation` (ventilation exacte brute / normalisée / pondérée).
  - `reporting.Report` : trace d'audit de chaque export (`created_by`, `filters_json`, `export_format`, `row_count`, `created_at`).
