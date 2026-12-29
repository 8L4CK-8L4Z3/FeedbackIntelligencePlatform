# Feedback Intelligence Platform (PulseRH)

Plateforme interne complète de gestion des suggestions employés alimentée par l'intelligence artificielle et l'analyse de données, conçue dans le design system **Swiss-Bento bi-thème** (Precision Light & Obsidian Dark) issu de la référence Stitch `03 · Toutes les suggestions`.

> **Démo en ligne (100 % gratuite, données IA réelles) :** [https://feedbackintelligenceplatform.onrender.com](https://feedbackintelligenceplatform.onrender.com)
> *(Hébergée sur Render Free + Neon PostgreSQL `pgvector` pré-alimenté avec `DistilCamemBERT` et `multilingual-e5-small`. Premier réveil après inactivité : ~30–60 s.)*

> **Périmètre strict (anti-objectifs) :** Cette application vise exclusivement **l'amélioration collective et le climat interne**. Elle n'implémente ni paie, ni recrutement, ni présences, ni congés, ni évaluations individuelles de performance.

---

## Documentation dédiée

- **Guide Utilisateur complet (Employé, Responsable RH, Administrateur) :** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Création de comptes & import en masse (CSV / Excel) :** [docs/IMPORTS.md](docs/IMPORTS.md)
- **Documentation Technique & API (endpoints, HTMX, JSON, exports, Celery, `ai_engine`, DB) :** [docs/API_DOCS.md](docs/API_DOCS.md)
- **Guide d'hébergement & démo en ligne avec IA réelle :** [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)

---

## Fonctionnalités clés

- **Tableau de bord analytique (100 % dynamique) :** KPI calculés en temps réel depuis PostgreSQL + 6 graphiques interactifs Chart.js (dégradés, anneaux segmentés avec total centré, étiquettes directes, tooltips pourcentage, **cliquer pour filtrer** vers `/suggestions/` et réactivité clair/sombre).
- **Écran de connexion sécurisé (`DEMO_MODE`) :** Le panneau *Pré-remplir en un clic* (comptes de démo) est strictement masqué par défaut (`DEMO_MODE=False`) et affiché uniquement lorsque `DEMO_MODE=True` (`scripts/demo.sh` et démos publiques).
- **Gestion des suggestions & recherche française tolérante :** Full-Text Search PostgreSQL (`config="french"`), `unaccent`, trigrammes `pg_trgm` (fautes de frappe), lookup direct `FB-XXX`, filtres multi-critères, pagination et textes originaux **strictement immuables**.
- **Anonymat & intégrité des votes :** Option d'anonymat côté UI, anti-double vote atomique (`select_for_update()` + `F("vote_count") + 1` + `UniqueConstraint` DB + HTTP `409 Conflict` + toast d'erreur et animation shake).
- **Moteur IA CPU-only (`ai_engine/`) :**
  - Analyse de sentiment : `cmarkea/distilcamembert-base-sentiment` (`sentencepiece` + `protobuf` inclus ; `1–2★ → Négatif`, `3★ → Neutre`, `4–5★ → Positif`).
  - Embeddings 384 dim. : `intfloat/multilingual-e5-small` (préfixes obligatoires `"passage: "` et `"query: "`), stockés dans PostgreSQL via `pgvector` + index HNSW. En vrai mode IA, les similarités E5 se situent typiquement dans `[0,785 – 0,945]` (seuil conseillé **`0,86–0,88`** ; `0,72` en mode simulation).
  - Mots-clés `TfidfVectorizer` avec liste explicite de mots vides français (`FRENCH_STOP_WORDS`).
  - Regroupement sémantique `AgglomerativeClustering` cosinus, fusion atomique avec `GroupMergeHistory`, et verrouillage manuel `is_manual_override=True`.
  - Mode `AI_MOCK_MODE=True` hors ligne pour les tests et démonstrations rapides ; `scripts/demo.sh` configure automatiquement `HF_HOME=.hf_cache` en local (Docker Compose utilise le volume persistant `/cache/huggingface`).
- **Priorisation transparente (0–100) :** Score pondéré configurable ($w_v + w_a + w_t = 1{,}00$), normalisation min-max protégée contre la division par zéro, ancienneté figée sur `Réalisé` et **garantie 0 vote**.
- **Workflow 4 étapes & délais réels :** `Reçu → Étudié → Retenu → Réalisé`, `StatusHistory` immuable et calcul exact des durées moyennes par étape et par thème.
- **Rapports et exportations filtrés :** CSV (`utf-8-sig`), Excel (`.xlsx` via `openpyxl`, 2 feuilles) et PDF exécutif (`WeasyPrint` + graphiques `matplotlib` générés côté serveur).
- **Comptes, mots de passe & import en masse (CSV / Excel) :** création de comptes scoped par rôle (`/comptes/nouveau/`), changement de mot de passe libre-service (`/mot-de-passe/`), import transactionnel tout-ou-rien de comptes et de suggestions (`/importer/<comptes|suggestions>/`, modèles téléchargeables, limite 100 lignes / 2 Mo, rejet des macros/XXE/formules, analyse IA par lot via `analyze_import_task`), protection contre l'injection de formules CSV/Excel et verrouillage `UserAdmin` strictement réservé à `is_admin`.
- **UI/UX responsive & identité visuelle PulseRH :** bouton unique Clair/Sombre adaptatif, logos bi-thème haute résolution (`pulserh-logo.png` en ardoise foncée pour le mode clair / `pulserh-logo-dark.png` en blanc pour le mode sombre) + icône/favicon `pulserh-icon.png` / `favicon.ico`, badge de rôle préservé dans la barre latérale, zéro débordement testé de `390×844` à `1440×900`.

---

## Architecture du projet

```text
FeedbackIntelligencePlatform/
├── config/                  # settings.py, settings_test.py, urls.py, celery.py, wsgi.py
├── apps/
│   ├── accounts/            # User personnalisé, rôles RBAC, login/logout, administration,
│   │                        # création de comptes, mot de passe, import CSV/Excel (intake.py)
│   ├── feedback/            # Theme, Suggestion (+VectorField), Vote, SuggestionGroup,
│   │                        # GroupMergeHistory, StatusHistory, SentimentAnalysis,
│   │                        # PriorityConfig, PriorityCalculation, seed_suggestions
│   ├── analytics/           # KPI dynamiques, API JSON Chart.js, suivi des délais
│   └── reporting/           # Report, filtres partagés, exports CSV / XLSX / PDF
├── ai_engine/
│   ├── text_preprocessor.py # Nettoyage français + FRENCH_STOP_WORDS + TF-IDF
│   ├── sentiment_analyzer.py# DistilCamemBERT 5★→3 classes + mode simulation
│   ├── embedding_service.py # multilingual-e5-small ("passage:"/"query:") + mode simulation
│   ├── clustering_service.py# AgglomerativeClustering cosinus + fusion + override lock
│   └── priority_engine.py   # Moteur min-max pondéré + ventilation complète
├── templates/               # base.html (HTMX CSRF), partials/, vues modules, pdf/report.html
├── assets/src/input.css     # Source Tailwind v4 (tokens Stitch Swiss-Bento)
├── static/                  # CSS compilé, vendor JS (HTMX/Alpine/Chart.js), images SVG
├── scripts/
│   ├── demo.sh              # Setup & lancement démo en 1 commande (Docker ou Podman)
│   ├── kill.sh              # Arrêt propre Docker/Podman + processus locaux (libère la RAM)
│   └── generate_brand_icons.py # Vectorisation Bézier des logos SVG alternatifs
├── docs/
│   ├── API_DOCS.md          # Documentation technique & API complète
│   ├── DEPLOYMENT.md        # Guide d'hébergement démo complète avec IA réelle
│   ├── IMPORTS.md           # Création de comptes & import en masse CSV/Excel
│   └── USER_GUIDE.md        # Guide utilisateur par rôle (Employé, RH, Admin)
├── tests/                   # Suite pytest-django (28 tests : core + RBAC/DEMO_MODE + imports)
├── package.json             # Raccourcis de commandes (zéro dépendance npm)
├── pyproject.toml           # Dépendances uv (index PyTorch CPU explicite)
├── uv.lock
├── Dockerfile               # uv + PyTorch CPU + libs WeasyPrint + polices FR + Tailwind CLI
├── docker-compose.yml       # db (pgvector:pg19), redis, web (gunicorn), worker (celery)
├── .env.example
├── manage.py
└── README.md
```

---

## Démarrage rapide (3 méthodes)

### Méthode 1 — Commande unique `npm run demo` (recommandée)

Lance automatiquement : `.env`, détection Docker/Podman, démarrage de PostgreSQL 19 + `pgvector` (`fip-pg19`), `uv sync`, `tailwind build`, `collectstatic`, `migrate`, `seed_suggestions` (100 suggestions), puis **Gunicorn** (port `8000`, ou bascule automatique sur `8010` si occupé).

```bash
npm run demo
```

*(Sans `npm`, utilisez directement : `bash scripts/demo.sh`.)*

Variantes utiles :
- `npm run demo:setup` — prépare DB, dépendances, CSS, migrations et seed sans démarrer le serveur.
- `npm run demo:reset` — réinitialise proprement les 100 suggestions de démonstration et lance le serveur.
- `npm run demo:real-ai` — démarre avec les vrais modèles Hugging Face (`AI_MOCK_MODE=False`).
- `npm run demo:stop` / `npm run stop` / `npm run kill` — arrête proprement la stack Docker Compose, les conteneurs `fip-pg19`/`fip-pg` (Docker/Podman) et tous les processus locaux liés au projet (Gunicorn, Celery, etc.) via [scripts/kill.sh](scripts/kill.sh).

> **Note :** `package.json` regroupe les raccourcis CLI et inclut `@neon/config` + `@neon/env` pour la liaison optionnelle à Neon via `neon.ts` (le `Dockerfile` reste 100 % sans Node.js).

### Méthode 2 — Docker Compose (stack complète : web + worker Celery + PostgreSQL + Redis)

*(Assurez-vous que le daemon Docker est actif et que le port `5432` est libre — arrêtez `fip-pg19` si besoin via `npm run demo:stop`.)*

```bash
cp .env.example .env
# Par défaut sur le port 8000 (utilisez WEB_PORT=8010 npm run docker:up si 8000 est occupé)
WEB_PORT=8010 docker compose up --build -d
npm run docker:seed     # équivalent à : docker compose exec web uv run --no-sync python manage.py seed_suggestions
```

Accès : [http://localhost:8010](http://localhost:8010) (ou `:8000` si lancé sans `WEB_PORT`) · Arrêt : `npm run docker:down`.

> **Astuce vrai mode IA + Docker :** `.env.example` active `AI_MOCK_MODE=False` et `CELERY_TASK_ALWAYS_EAGER=False` par défaut. Pour calibrer le clustering E5 réel après le seed, réglez `Seuil similarité IA` à **`0,88`** dans `/administration/` puis cliquez sur **Relancer le regroupement IA** dans `/groupes/`.

### Méthode 3 — Développement local manuel (`uv`)

```bash
uv sync --python 3.12
cp .env.example .env
# Assurez-vous que PostgreSQL 19 (pgvector, unaccent, pg_trgm) est démarré sur 127.0.0.1:5432.
npm run tailwind:build
npm run collectstatic
npm run migrate
npm run seed
npm run dev
```

---

## Comptes de démonstration & RBAC

| Rôle | Identifiant | Mot de passe | Matricule | Accès clés |
|------|-------------|--------------|-----------|------------|
| **Administrateur** | `admin` | `Admin1234!` | `ADM-001` | Tout RH + `/administration/` (utilisateurs, thèmes, poids, seuil IA) + `/django-admin/` |
| **Responsable RH** | `rh` | `Rh123456!` | `RH-001` | Tout Employé + transitions de statut, fusion/déplacement de groupes, rapports & exports |
| **Employé** | `employe` | `Employe123!` | `EMP-042` | Tableau de bord, recherche, soumission (anonyme possible), vote unique, consultation |

---

## Référence complète des commandes

### Scripts `package.json`

| Commande | Action |
|----------|--------|
| `npm run demo` | Setup complet (DB, venv, CSS, migrations, seed) + lancement Gunicorn |
| `npm run demo:setup` | Setup complet sans démarrer Gunicorn (`--setup-only`) |
| `npm run demo:reset` | Réinitialise la base de démo (100 suggestions) + lance Gunicorn |
| `npm run demo:real-ai` | Lance en mode IA réelle Hugging Face (`AI_MOCK_MODE=False`) |
| `npm run demo:stop` | Arrête tout le projet (Docker Compose, Podman `fip-pg19`/`fip-pg`, processus locaux) via `scripts/kill.sh` |
| `npm run stop` | Alias de `bash scripts/kill.sh` |
| `npm run kill` | Alias de `bash scripts/kill.sh` (passer `-- --volumes` pour effacer aussi les volumes Docker) |
| `npm run dev` | Démarre Gunicorn avec rechargement auto (`--reload`) sur `127.0.0.1:8000` |
| `npm run migrate` | Applique les migrations Django sur PostgreSQL |
| `npm run makemigrations` | Génère de nouvelles migrations Django |
| `npm run seed` | Exécute `seed_suggestions` (idempotent) |
| `npm run seed:reset` | Réinitialise et régénère les 100 suggestions (`--reset`) |
| `npm run tailwind:build` | Compile `assets/src/input.css` → `static/css/tailwind.css` |
| `npm run collectstatic` | Rassemble et post-traite les fichiers statiques dans `staticfiles/` |
| `npm run test` | Lance la suite complète `pytest -v` |
| `npm run lint` | Vérifie le code avec `ruff check` |
| `npm run check` | Exécute `python manage.py check` |
| `npm run docker:up` | Construit et démarre la stack `docker-compose.yml` |
| `npm run docker:down` | Arrête et supprime les conteneurs `docker-compose.yml` |
| `npm run docker:seed` | Lance `seed_suggestions` dans le conteneur `web` |
| `npm run icons:generate -- <image.png> --out-dir static/images` | Régénère `expressive-pulse-light.svg` et `expressive-pulse-dark.svg` |

### Commandes Django & Maintenance utiles

```bash
# Vérifier les extensions PostgreSQL installées
podman exec fip-pg19 psql -U fip_user -d fip_db -c "\dx"

# Ouvrir un shell Django
DATABASE_URL=postgresql://fip_user:fip_pass@127.0.0.1:5432/fip_db uv run python manage.py shell

# Créer un superutilisateur personnalisé
DATABASE_URL=postgresql://fip_user:fip_pass@127.0.0.1:5432/fip_db uv run python manage.py createsuperuser

# Lancer un worker Celery dédié (avec Redis actif)
uv run celery -A config worker --loglevel=info --concurrency=1
```

---

## Variables d'environnement (`.env.example`)

| Variable | Valeur par défaut | Description |
|----------|-------------------|-------------|
| `SECRET_KEY` | `dev-insecure-...` | Clé secrète Django (à remplacer en production) |
| `DEBUG` | `True` (`False` en Docker) | Mode débogage Django |
| `DEMO_MODE` | `False` (`True` via `demo.sh`) | Affiche le panneau *Pré-remplir en un clic* (comptes de démo) sur `/login/` uniquement si `True` |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,0.0.0.0` | Hôtes autorisés séparés par des virgules |
| `CSRF_TRUSTED_ORIGINS` | *(vide)* | Origines HTTPS de confiance derrière reverse proxy (ex. `https://demo.exemple.com`) |
| `DATABASE_URL` | `postgresql://fip_user:fip_pass@db:5432/fip_db` | URL PostgreSQL 19 + `pgvector` |
| `REDIS_URL` | `redis://redis:6379/0` | URL Redis 7 |
| `CELERY_BROKER_URL` | `redis://redis:6379/0` | Broker Celery |
| `CELERY_RESULT_BACKEND` | `redis://redis:6379/1` | Backend de résultats Celery |
| `CELERY_TASK_ALWAYS_EAGER` | `False` | Exécute les tâches dans le processus web (mode mémoire sans Redis) |
| `AI_MOCK_MODE` | `False` | `True` pour des résultats déterministes hors ligne sans téléchargement HF |
| `HF_HOME` | `/cache/huggingface` | Dossier de cache persistant des poids Hugging Face |
| `POSTGRES_DB` / `USER` / `PASSWORD` | `fip_db` / `fip_user` / `fip_pass` | Identifiants du conteneur PostgreSQL |

---

## Tests automatisés (`pytest-django`)

Exécution :

```bash
npm run test
```

Les tests s'appuient sur `config.settings_test` (`AI_MOCK_MODE=True`, `CELERY_TASK_ALWAYS_EAGER=True`) et valident PostgreSQL 19 + `pgvector` :

1. **`tests/test_voting.py`** — Anti-double vote (contrainte unique DB + HTTP `409` + compteur inchangé).
2. **`tests/test_clustering.py`** — Fusion de groupes préservant textes originaux, dates, votes + `GroupMergeHistory`.
3. **`tests/test_clustering.py`** — Protection des regroupements manuels (`is_manual_override=True`) lors du re-clustering automatique.
4. **`tests/test_priority.py`** — Suggestions à `0` vote (visibilité, classement, sécurité division par zéro).
5. **`tests/test_workflow.py`** — Transitions `Reçu → Étudié → Retenu → Réalisé` + `StatusHistory` + jalons.
6. **`tests/test_analytics.py`** — Exactitude des délais moyens par étape et par thème (réalisées vs en cours).
7. **`tests/test_reporting.py`** — Exports filtrés CSV (`utf-8-sig`), Excel (`.xlsx`) et PDF (`WeasyPrint` + `matplotlib`).
8. **`tests/test_rbac.py`** — Matrice d'accès stricte Employé / Responsable RH / Administrateur, masquage d'auteur anonyme dans la timeline et affichage de *Pré-remplir en un clic* uniquement lorsque `DEMO_MODE=True`.
9. **`tests/test_intake.py`** — Création de comptes scoped par rôle, changement de mot de passe, import CSV/Excel sécurisé (doublons, rôles interdits, formules/macros/taille, rollback atomique, ré-import des rapports PulseRH), analyse IA par lot, protection formule CSV/XLSX et verrouillage `UserAdmin`.

---

## Publication sur GitHub & CI

Le dépôt inclut `.gitignore` (exclut `.env`, `.venv/`, `.hf_cache/`, `.tailwind-cli/`, `staticfiles/`), une licence **GNU GPL v3.0 (`GPL-3.0-or-later`)** ([LICENSE](LICENSE)) et un workflow GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) qui exécute `ruff check`, la vérification zéro-CUDA, `tailwind build`, `collectstatic`, `manage.py check` et `pytest -v` sur un service `pgvector/pgvector:pg19`.

```bash
git remote add origin https://github.com/8L4CK-8L4Z3/FeedbackIntelligencePlatform.git
git push -u origin main
```

---

## Dépannage

- **Port `8000` déjà occupé :** `npm run demo` bascule automatiquement sur le port `8010` (ou passez `PORT=8020 npm run demo`).
- **Premier vote lent en local sans Redis :** vérifiez que `CELERY_TASK_ALWAYS_EAGER=True` est activé ; [config/settings.py](config/settings.py) désactive alors automatiquement la persistance de résultat Redis (`CELERY_TASK_STORE_EAGER_RESULT=False`).
- **Le daemon Docker n'est pas démarré :** `npm run demo` utilise automatiquement Podman s'il est installé. Pour Docker Compose, démarrez d'abord le service Docker (`sudo systemctl start docker`).
- **Changements dans les templates non visibles sous Gunicorn :** redémarrez Gunicorn (ou lancez `npm run dev` avec `--reload`).
- **Changements CSS Tailwind non visibles :** exécutez `npm run tailwind:build && npm run collectstatic` puis rafraîchissez le navigateur (hard reload `Ctrl+Shift+R`).
