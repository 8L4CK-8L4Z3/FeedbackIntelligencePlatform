# Guide d'hébergement & démo en ligne — PulseRH

Ce guide présente **toutes les options réalistes** pour héberger **Feedback Intelligence Platform (PulseRH)** — y compris **100 % gratuitement sans Oracle Cloud et sans carte bancaire**, ainsi que l'explication exacte des limites de **Cloudflare Free Tier**.

Pour la configuration générale du projet, consultez [README.md](../README.md).

---

## 1. Tableau comparatif rapide

| Option | Coût | Carte requise ? | IA réelle ? | PostgreSQL + `pgvector` | Recommandation |
|--------|------|-----------------|-------------|-------------------------|----------------|
| **Hugging Face Spaces + Neon** | **\$0 / mois** | **Non** | **Oui** (ou Mock) | Neon gratuit (1 Go) | **Meilleure option 100 % gratuite sans Oracle** |
| **Render Free + Neon** | **\$0 / mois** | **Non** | Non (Mock uniquement) | Neon gratuit (1 Go) | Alternative légère sans PyTorch |
| **Cloudflare Tunnel + PC local** | **\$0 / mois** | **Non** | **Oui** (local) | PG 19 local | Démo temporaire depuis votre machine |
| **Cloudflare Workers Free seul** | — | — | **Non** | **Non** (`pgvector` / Django) | **Non compatible** (voir section 3) |
| **Oracle Cloud Always Free (ARM)** | **\$0 / mois** | Oui (vérif.) | **Oui** | PG 19 Docker | Stack complète 24/7 si votre compte passe |
| **Hetzner CX22 + Docker Compose** | ~€4–5 / mois | Oui | **Oui** | PG 19 Docker | Meilleure option payante ultra-fiable |
| **Railway / Render Standard** | ~\$15–\$55 / mois | Oui | **Oui** | Postgres managé | PaaS clé en main |

---

## 2. Options 100 % gratuites SANS Oracle et SANS carte bancaire

### Option A (recommandée) — Hugging Face Spaces (Docker) + Neon

**Pourquoi c'est la meilleure option gratuite sans Oracle :**
- **Hugging Face Spaces (CPU Basic)** offre **2 vCPU et 16 Go de RAM gratuitement**, sans carte bancaire.
- **Neon (Free Tier)** fournit PostgreSQL managé avec `pgvector`, `unaccent` et `pg_trgm` (**1 Go de stockage**, **100 CU-heures/mois**) et se réveille automatiquement en quelques centaines de millisecondes (contrairement à Supabase Free qui se met en pause définitive après 7 jours d'inactivité).
- Aucun serveur Redis requis grâce à `CELERY_TASK_ALWAYS_EAGER=True`.
- Fonctionne aussi bien en mode **IA simulée** (`AI_MOCK_MODE=True`, démarrage ~3 s) qu'en mode **IA réelle** (`AI_MOCK_MODE=False`, téléchargement rapide depuis le réseau Hugging Face).

#### Adaptations pour déployer sur Hugging Face Spaces

1. Créez une base gratuite sur Neon et copiez sa chaîne `DATABASE_URL` (`postgresql://...?sslmode=require`).
2. Créez un Space (SDK **`Docker`**, matériel **`CPU basic — Free`**).
3. Dans le Space, exposez le port **`7860`**, utilisez un utilisateur non-root (`UID 1000`), définissez `HF_HOME=/tmp/huggingface`, et démarrez avec :
   ```sh
   uv run --no-sync python manage.py migrate --noinput && \
   uv run --no-sync python manage.py seed_suggestions && \
   uv run --no-sync gunicorn config.wsgi:application --bind 0.0.0.0:7860 --workers 1 --threads 4 --timeout 180
   ```
4. Ajoutez ces **Space Secrets / Variables** :
   ```env
   SECRET_KEY=<cle-secrète-aléatoire-unique>
   DEBUG=False
   DEMO_MODE=True
   ALLOWED_HOSTS=.hf.space,localhost,127.0.0.1
   CSRF_TRUSTED_ORIGINS=https://*.hf.space
   TRUST_PROXY_HEADERS=True
   DATABASE_URL=<votre-url-neon-sslmode-require>
   CELERY_TASK_ALWAYS_EAGER=True
   AI_MOCK_MODE=True   # passez à False pour l'IA réelle (pensez au seuil 0.88)
   HF_HOME=/tmp/huggingface
   ```
5. **Limite à connaître :** un Space gratuit s'endort après ~48 h sans visite (le réveil automatique prend ~20–60 s).

---

### Option B — Render Free (512 Mo RAM) + Neon *(mode Mock IA uniquement)*

Si vous préférez un déploiement Git direct hors Hugging Face, **uniquement avec `AI_MOCK_MODE=True`** :
- **Render Free Web Service** offre **512 Mo RAM** (sans carte bancaire).
- **Important :** ne installez **pas** PyTorch/Transformers/Sentence-Transformers sur 512 Mo RAM (OOM-kill garanti) — créez un `requirements-demo.txt` allégé sans les paquets ML, activez `AI_MOCK_MODE=True` + `CELERY_TASK_ALWAYS_EAGER=True`, et branchez Neon (`DATABASE_URL`).
- Le service se met en veille après ~15 min d'inactivité (premier chargement ~30–60 s).

---

### Option C — Démo locale exposée gratuitement via Cloudflare Tunnel

Si vous souhaitez montrer la **vraie stack complète (PostgreSQL 19 + Redis + Celery + IA réelle)** pendant une soutenance ou un entretien, **sans rien héberger** :

```bash
# 1. Démarrez la stack locale
cd FeedbackIntelligencePlatform
WEB_PORT=8010 docker compose up -d

# 2. Exposez-la en HTTPS gratuitement avec cloudflared (URL temporaire *.trycloudflare.com)
cloudflared tunnel --url http://127.0.0.1:8010
```

Ajoutez temporairement `CSRF_TRUSTED_ORIGINS=https://*.trycloudflare.com` et `ALLOWED_HOSTS=*` (démo locale uniquement) puis redémarrez `web`.

---

## 3. Pourquoi Cloudflare Free Tier *seul* ne peut pas héberger Django + PulseRH

Cloudflare est excellent comme proxy/CDN/DNS/Tunnel, mais **son offre gratuite Workers ne peut pas exécuter cette application seule** (même en `AI_MOCK_MODE=True`) :

1. **Limite CPU Free Tier (10 ms par requête) :** le démarrage de Django via Python Workers (Pyodide/WebAssembly) dépasse largement les `10 ms` gratuits. Même Cloudflare recommande officiellement le plan **Workers Paid (\$5/mois)** pour `django-cf`.
2. **Base de données incompatible :** **Cloudflare D1** est basé sur SQLite (pas de PostgreSQL, pas de `pgvector`, pas de `unaccent`, pas de `pg_trgm`, pas de Full-Text Search français, et pas de transactions complètes).
3. **Dépendances natives C/Linux :** `WeasyPrint` (Pango/Cairo/GDK-Pixbuf), `matplotlib`, `psycopg`, `scikit-learn` et `PyTorch` ne fonctionnent pas dans Pyodide/V8.
4. **Cloudflare Containers** (qui permettrait un vrai conteneur Docker Linux) requiert également le plan **Workers Paid (\$5/mois + facturation à l'usage)**.

> **En résumé :** utilisez **Cloudflare gratuitement** pour le DNS, le HTTPS/WAF ou **Cloudflare Tunnel**, mais hébergez le conteneur Python sur **Hugging Face Spaces (gratuit)** ou un **VPS**.

---

## 4. Besoins matériels pour la stack complète avec IA réelle

| Composant | RAM estimée (actif) | Remarques |
|-----------|---------------------|-----------|
| `web` (Gunicorn, 2 workers) | ~250–350 Mo | Rendu Django/HTMX, Chart.js JSON, WeasyPrint |
| `worker` Celery (`--concurrency=1`) | ~900–1 300 Mo | DistilCamemBERT + multilingual-e5-small (CPU) |
| `db` (PostgreSQL 19 + `pgvector`) | ~150–300 Mo | Index HNSW 384 dim. + FTS français |
| `redis` (Redis 7) | ~30–50 Mo | Broker Celery |
| **Total recommandé** | **4 Go RAM / 2 vCPU** | **Minimum strict : 2 Go RAM + 2 Go swap** |

---

## 5. Option VPS + Docker Compose + Caddy (HTTPS auto, 24/7)

Si vous utilisez un VPS Linux (ex. **Hetzner Cloud CX22** ~€4–5/mois pour 4 Go RAM, ou **Oracle Cloud Always Free** *Ampere A1* — 2 OCPU / **12 Go RAM** pour les nouveaux comptes) :

```bash
# 1. Installer Docker + Caddy
curl -fsSL https://get.docker.com | sh
sudo apt-get update && sudo apt-get install -y caddy

# 2. Cloner et configurer
git clone https://github.com/<votre-utilisateur>/FeedbackIntelligencePlatform.git
cd FeedbackIntelligencePlatform
cp .env.example .env
```

Générez une clé secrète forte :

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Configurez `.env` :

```env
SECRET_KEY=<votre-cle-secrète-unique>
DEBUG=False
DEMO_MODE=True
ALLOWED_HOSTS=demo.votre-domaine.com,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://demo.votre-domaine.com
TRUST_PROXY_HEADERS=True

POSTGRES_DB=fip_db
POSTGRES_USER=fip_user
POSTGRES_PASSWORD=<mot-de-passe-solide>
DATABASE_URL=postgresql://fip_user:<mot-de-passe-solide>@db:5432/fip_db

REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/0
CELERY_RESULT_BACKEND=redis://redis:6379/1
CELERY_TASK_ALWAYS_EAGER=False

AI_MOCK_MODE=False
HF_HOME=/cache/huggingface
```

> **Note PostgreSQL 19 :** [docker-compose.yml](../docker-compose.yml) monte le volume sur `/var/lib/postgresql` (et non `/var/lib/postgresql/data`), conformément à PostgreSQL 18+/19 (`PGDATA=/var/lib/postgresql/19/docker`).

```bash
# 3. Démarrer la stack
WEB_PORT=8000 docker compose up --build -d

# 4. Initialiser les 100 suggestions et calibrer le clustering E5 réel (seuil 0.88)
docker compose exec web uv run --no-sync python manage.py seed_suggestions
docker compose exec web uv run --no-sync python manage.py shell -c "
from apps.feedback.models import PriorityConfig
from ai_engine.clustering_service import run_semantic_clustering
cfg = PriorityConfig.get_solo()
cfg.similarity_threshold = 0.88
cfg.save(update_fields=['similarity_threshold'])
print(run_semantic_clustering(similarity_threshold=0.88))
"
```

Reverse proxy Caddy (`/etc/caddy/Caddyfile`) :

```caddyfile
demo.votre-domaine.com {
    reverse_proxy 127.0.0.1:8000
}
```

Puis `sudo systemctl reload caddy`. *(Fermez les ports `5432` et `6379` au public via `ufw` — exposez uniquement `22`, `80` et `443`.)*

---

## 6. Checklist sécurité & exploitation avant mise en ligne

- [ ] `DEBUG=False` et `SECRET_KEY` aléatoire unique.
- [ ] `DEMO_MODE=False` en production interne (activez `DEMO_MODE=True` **uniquement** sur une démo publique/locale pour afficher le pré-remplissage en un clic sur `/login/`).
- [ ] `ALLOWED_HOSTS` restreint à votre domaine exact.
- [ ] `CSRF_TRUSTED_ORIGINS` renseigné avec `https://` et `TRUST_PROXY_HEADERS=True`.
- [ ] Mot de passe PostgreSQL fort ; ports `5432` et `6379` fermés à Internet.
- [ ] Worker Celery limité à `--concurrency=1` (ou `2` max avec ≥ 6 Go RAM).
- [ ] Volume persistant monté sur `/cache/huggingface` en mode IA réelle.
- [ ] Sauvegarde PostgreSQL 19 :
  ```bash
  docker compose exec -T db pg_dump -U fip_user fip_db > backup_fip_pg19.sql
  ```
