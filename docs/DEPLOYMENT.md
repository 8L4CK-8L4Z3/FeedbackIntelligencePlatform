# Guide d'hébergement & démo en ligne — PulseRH

Ce guide présente **toutes les options vérifiées** pour héberger **Feedback Intelligence Platform (PulseRH)** — y compris la configuration **100 % gratuite (Render Free + Neon Free)** actuellement en ligne, ainsi que les limites exactes de **Hugging Face Spaces**, **Cloudflare Workers Free**, **Oracle Cloud** et des **VPS**.

Pour la configuration générale du projet, consultez [README.md](../README.md).

> **Démo en ligne vérifiée (100 % gratuite, sans carte bancaire) :**
> [https://feedbackintelligenceplatform.onrender.com](https://feedbackintelligenceplatform.onrender.com)

---

## 1. Tableau comparatif rapide (vérifié décembre 2026)

| Option | Coût | Carte requise ? | IA réelle ? | PostgreSQL + `pgvector` | Statut |
|--------|------|-----------------|-------------|-------------------------|--------|
| **Render Free + Neon Free** | **\$0 / mois** (jamais facturé) | **Non** | Données pré-générées en **IA réelle** + runtime Mock (`512 Mo`) | Neon gratuit (1 Go, `pgvector`) | **Recommandée & vérifiée en ligne** |
| **Cloudflare Tunnel + PC local** | **\$0 / mois** | **Non** | **Oui** (live complet) | PG 19 Docker local | Idéal pour démos live ponctuelles |
| **Oracle Cloud Always Free (ARM)** | **\$0 / mois** | Oui (vérif.) | **Oui** (live 24/7) | PG 19 Docker | 2 OCPU / 12 Go RAM si compte éligible |
| **Hetzner CX22 + Docker Compose** | ~€4–5 / mois | Oui | **Oui** (live 24/7) | PG 19 Docker | Meilleure option payante |
| **Hugging Face Spaces (Gradio / Docker)** | **\$9 / mois** (PRO) | Oui | **Oui** | Externe (Neon) | `cpu-basic` Gradio/Docker **payant** (`HTTP 402` gratuit) |
| **Cloudflare Workers Free seul** | — | — | **Non** | **Non** | **Incompatible** (limite CPU 10 ms, D1 SQLite) |
| **Railway / Render Standard** | ~\$15–\$55 / mois | Oui | **Oui** | Postgres managé | PaaS clé en main |

---

## 2. Option 1 (recommandée & vérifiée live) — Render Free + Neon Free (\$0 forever)

**Avantages clés :**
- **0 \$ / mois sans carte bancaire** : Render Free offre **750 heures/mois** (un mois complet = 744 h) et **512 Mo RAM** ; si vous atteignez la limite, Render **suspend** simplement le service jusqu'au 1er du mois suivant sans jamais facturer.
- **Neon Free** fournit PostgreSQL managé avec `pgvector` (**1 Go**, **100 CU-h/mois**, auto-scale-to-zero sans expiration à 30 jours contrairement à Render Postgres Free).
- **Astuce IA réelle sous 512 Mo RAM :** les modèles PyTorch/Transformers étant chargés paresseusement, vous pouvez exécuter `migrate` + `seed_suggestions` **une seule fois en local** avec `AI_MOCK_MODE=False` directement vers Neon, puis laisser Render tourner avec `AI_MOCK_MODE=True` (~120–160 Mo RAM). Les 100 suggestions affichent alors de **vrais scores `DistilCamemBERT`**, de **vrais vecteurs `multilingual-e5-small`** et **26 vrais clusters** !

### Étape 1 — Créer et pré-remplir Neon PostgreSQL

1. Créez un projet gratuit sur [https://console.neon.tech](https://console.neon.tech).
2. *(Optionnel)* Liez-le localement avec le CLI Neon (`neon init`) — ce dépôt inclut [neon.ts](../neon.ts).
3. Pour initialiser les migrations et **100 suggestions en IA réelle** depuis votre poste (sans jamais afficher la chaîne de connexion) :
   ```bash
   export DATABASE_URL="<URL_DIRECTE_NEON_AVEC_sslmode=require>"
   export AI_MOCK_MODE=False
   export CELERY_TASK_ALWAYS_EAGER=True
   uv run python manage.py migrate --noinput
   uv run python manage.py seed_suggestions
   uv run python manage.py shell -c "
   from apps.feedback.models import PriorityConfig
   from ai_engine.clustering_service import run_semantic_clustering
   cfg = PriorityConfig.get_solo()
   cfg.similarity_threshold = 0.88
   cfg.save(update_fields=['similarity_threshold'])
   print(run_semantic_clustering(similarity_threshold=0.88))
   "
   ```

### Étape 2 — Configurer le Web Service sur Render

1. Sur [https://dashboard.render.com](https://dashboard.render.com) → **New + → Web Service** → connectez votre dépôt GitHub (`main`).
2. **Paramètres exacts :**
   - **Language :** `Docker` *(indispensable pour WeasyPrint / Pango / Cairo / polices françaises)*
   - **Compute :** `Free` (`\$0 / month`, `0.1 CPU`, `512 MB RAM`)
   - **Advanced → Health Check Path :** `/login/` *(renvoie `200 OK` ; `/` renvoie `302`)*
   - **Advanced → Docker Command** *(**NE PAS** encapsuler dans `sh -c "..."`, sinon erreur `status 127`)* :
     ```text
     uv run --no-sync gunicorn config.wsgi:application --bind 0.0.0.0:10000 --workers 1 --threads 4 --timeout 120
     ```
3. **Variables d'environnement :**

   | Clé | Valeur |
   |-----|--------|
   | `DATABASE_URL` | Chaîne directe Neon (`postgresql://...?sslmode=require`, sans guillemets ni préfixe `psql`) |
   | `SECRET_KEY` | Bouton **Generate** sur Render (clé aléatoire 50+ car.) |
   | `DEBUG` | `False` |
   | `DEMO_MODE` | `True` *(active *Pré-remplir en un clic* sur `/login/`)* |
   | `ALLOWED_HOSTS` | `.onrender.com,localhost,127.0.0.1` |
   | `CSRF_TRUSTED_ORIGINS` | `https://*.onrender.com` |
   | `TRUST_PROXY_HEADERS` | `True` |
   | `CELERY_TASK_ALWAYS_EAGER` | `True` |
   | `AI_MOCK_MODE` | `True` *(indispensable sur 512 Mo RAM)* |
   | `PYTHONUNBUFFERED` | `1` |

4. **Performances mesurées en conditions réelles sur Render Free :**
   - Cold start après 15 min d'inactivité : ~30–60 s
   - Export CSV (100 sugg.) : ~1,1 s (`32 Ko`)
   - Export Excel `.xlsx` (100 sugg.) : ~2,0 s (`22 Ko`)
   - Export PDF exécutif (`WeasyPrint` + 3 graphiques `matplotlib`) : ~18 s (`106 Ko`, zéro OOM)

---

## 3. Autres options gratuites & pourquoi Hugging Face / Cloudflare Free ne conviennent plus seuls

### Cloudflare Tunnel (`cloudflared`) — Démo live IA complète depuis votre machine (\$0)

```bash
WEB_PORT=8010 docker compose up -d
cloudflared tunnel --url http://127.0.0.1:8010
```

Ajoutez temporairement `CSRF_TRUSTED_ORIGINS=https://*.trycloudflare.com` (démo locale uniquement).

### Pourquoi Hugging Face Spaces n'est plus gratuit pour Django/Docker
Depuis les restrictions de tarification Hugging Face, la création de Spaces **Docker** et **Gradio `cpu-basic`** renvoie **`HTTP 402 Payment Required`** et exige un abonnement **PRO (\$9/mois)** — seuls les Spaces **Static HTML** restent gratuits.

### Pourquoi Cloudflare Workers Free seul est incompatible
1. **Limite CPU de 10 ms** par requête (Django sous Pyodide/WASM requiert le plan **Workers Paid \$5/mois**).
2. **Cloudflare D1** est basé sur SQLite (pas de `pgvector`, `unaccent`, `pg_trgm` ni FTS français).
3. **Dépendances natives C/Linux** (`WeasyPrint`, `matplotlib`, `psycopg`, `scikit-learn`, `PyTorch`) non supportées dans Pyodide/V8.
4. **Cloudflare Containers** nécessite aussi le plan **Workers Paid (\$5/mois + usage)**.

---

## 4. Option VPS + Docker Compose + Caddy (stack complète IA live 24/7)

| Composant | RAM estimée (actif) | Remarques |
|-----------|---------------------|-----------|
| `web` (Gunicorn, 2 workers) | ~250–350 Mo | Django/HTMX, Chart.js JSON, WeasyPrint |
| `worker` Celery (`--concurrency=1`) | ~900–1 300 Mo | DistilCamemBERT + multilingual-e5-small (CPU) |
| `db` (PostgreSQL 19 + `pgvector`) | ~150–300 Mo | Index HNSW 384 dim. + FTS français |
| `redis` (Redis 7) | ~30–50 Mo | Broker Celery |
| **Total recommandé** | **4 Go RAM / 2 vCPU** | Minimum strict : 2 Go RAM + 2 Go swap |

Adapté à **Hetzner Cloud CX22** (~€4–5/mois) ou **Oracle Cloud Always Free** (*Ampere A1*, **2 OCPU / 12 Go RAM** pour les nouveaux comptes).

```bash
curl -fsSL https://get.docker.com | sh
sudo apt-get update && sudo apt-get install -y caddy
git clone https://github.com/8L4CK-8L4Z3/FeedbackIntelligencePlatform.git
cd FeedbackIntelligencePlatform
cp .env.example .env   # Configurez SECRET_KEY, DEBUG=False, DEMO_MODE=True/False, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, TRUST_PROXY_HEADERS=True
WEB_PORT=8000 docker compose up --build -d
docker compose exec web uv run --no-sync python manage.py seed_suggestions
```

> **Note PostgreSQL 19 :** [docker-compose.yml](../docker-compose.yml) monte le volume sur `/var/lib/postgresql` (et non `/var/lib/postgresql/data`), conformément à PostgreSQL 18+/19 (`PGDATA=/var/lib/postgresql/19/docker`).

Reverse proxy Caddy (`/etc/caddy/Caddyfile`) :
```caddyfile
demo.votre-domaine.com {
    reverse_proxy 127.0.0.1:8000
}
```
Puis `sudo systemctl reload caddy` (laissez uniquement `22`, `80`, `443` ouverts via `ufw`).

---

## 5. Checklist sécurité & exploitation

- [ ] `DEBUG=False` et `SECRET_KEY` aléatoire unique.
- [ ] `DEMO_MODE=False` en production interne (`True` uniquement sur une démo publique/locale).
- [ ] `ALLOWED_HOSTS` restreint au domaine exact et `CSRF_TRUSTED_ORIGINS` configuré en `https://`.
- [ ] `TRUST_PROXY_HEADERS=True` derrière Render / Caddy / Cloudflare.
- [ ] Ports `5432` et `6379` fermés à Internet (en mode VPS).
- [ ] Worker Celery limité à `--concurrency=1` (ou `2` max avec ≥ 6 Go RAM).
- [ ] Sauvegarde PostgreSQL : `pg_dump "$DATABASE_URL" > backup_fip.sql`.
- [ ] Arrêt propre en local (Docker Compose, Podman `fip-pg19`/`fip-pg`, Gunicorn, Celery) : `npm run kill` (ou `bash scripts/kill.sh`).
- [ ] Les mises à jour de création de comptes, d'import CSV/Excel et de branding PulseRH ne requièrent **aucune nouvelle migration** sur Render + Neon (auto-déployées sur `main`).
