# Guide d'hébergement & démo complète avec IA réelle — PulseRH

Ce guide présente comment déployer **Feedback Intelligence Platform (PulseRH)** en ligne avec **toutes ses fonctionnalités actives** :
- **PostgreSQL 19** + `pgvector`, `unaccent`, `pg_trgm`
- **Redis 7** + worker **Celery** (`--concurrency=1`)
- **Moteur IA réel (CPU-only)** : `cmarkea/distilcamembert-base-sentiment` + `intfloat/multilingual-e5-small`
- **Exports complets** : CSV (`utf-8-sig`), Excel (`openpyxl`), PDF exécutif (`WeasyPrint` + `matplotlib`)

Pour la configuration générale du projet, consultez [README.md](../README.md).

---

## 1. Besoins matériels pour l'IA réelle

Même sans GPU et avec PyTorch CPU-only (aucune roue CUDA), les modèles transformers résident en RAM dès la première analyse :

| Composant | RAM estimée (actif) | Remarques |
|-----------|---------------------|-----------|
| `web` (Gunicorn, 2 workers) | ~250–350 Mo | Rendu Django/HTMX, Chart.js JSON, WeasyPrint |
| `worker` Celery (`--concurrency=1`) | ~900–1 300 Mo | Charge DistilCamemBERT + multilingual-e5-small (CPU) |
| `db` (PostgreSQL 19 + `pgvector`) | ~150–300 Mo | Index HNSW 384 dim. + FTS français |
| `redis` (Redis 7) | ~30–50 Mo | Broker Celery |
| **Total recommandé** | **4 Go RAM / 2 vCPU** | **Minimum strict : 2 Go RAM + 2 Go swap** |

> **Attention :** les offres gratuites PaaS à **512 Mo de RAM** (ex. Render Free, Fly.io 512 Mo) subiront un **OOM-kill** immédiat au chargement des modèles Hugging Face.

**Stockage disque :** prévoyez au moins **15–20 Go** (image Docker + ~500 Mo de cache `hf_cache` persistant + données PostgreSQL 19).

---

## 2. Option 1 (recommandée) — VPS + Docker Compose + Caddy (HTTPS auto)

C'est la solution la plus fidèle : **zéro modification d'architecture**, les 4 services (`db`, `redis`, `web`, `worker`) et le volume `hf_cache` fonctionnent exactement comme en local.

### Fournisseurs adaptés

| Fournisseur | Configuration | Coût indicatif | Remarques |
|-------------|---------------|----------------|-----------|
| **Oracle Cloud Always Free** | VM ARM Ampere A1 (jusqu'à 4 OCPU / **24 Go RAM**) | **\$0 / mois** | Excellent pour une démo gratuite 24/7. `pgvector/pgvector:pg19` et PyTorch CPU supportent `linux/arm64`. |
| **Hetzner Cloud CX22** | 2 vCPU x86 / **4 Go RAM** / 40 Go SSD | **~€4–5 / mois** | Très simple, rapide et fiable en Europe. |
| **OVH / DigitalOcean / Scaleway** | 2 vCPU / **4 Go RAM** | **~€12–24 / mois** | Bonnes alternatives managées UE. |

### Étapes de déploiement

#### 1. Préparer le serveur (Ubuntu 24.04)

```bash
# Installer Docker + Docker Compose plugin et Caddy
curl -fsSL https://get.docker.com | sh
sudo apt-get update && sudo apt-get install -y caddy
```

#### 2. Cloner le dépôt et configurer `.env`

```bash
git clone https://github.com/<votre-utilisateur>/FeedbackIntelligencePlatform.git
cd FeedbackIntelligencePlatform
cp .env.example .env
```

Générez une clé secrète forte et un mot de passe PostgreSQL :

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Renseignez `.env` :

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

> **Note importante PostgreSQL 19 :** [docker-compose.yml](../docker-compose.yml) monte le volume sur `/var/lib/postgresql` (et non `/var/lib/postgresql/data`), conformément au changement structurel de PostgreSQL 18+/19 (`PGDATA=/var/lib/postgresql/19/docker`).

#### 3. Construire et démarrer la stack

```bash
WEB_PORT=8000 docker compose up --build -d
docker compose ps
```

#### 4. Initialiser les 100 suggestions et calibrer le clustering réel

```bash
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

Le premier lancement télécharge automatiquement `cmarkea/distilcamembert-base-sentiment` et `intfloat/multilingual-e5-small` dans le volume persistant `hf_cache`.

#### 5. Configurer HTTPS automatique avec Caddy

Remplacez `/etc/caddy/Caddyfile` :

```caddyfile
demo.votre-domaine.com {
    reverse_proxy 127.0.0.1:8000
}
```

Puis rechargez Caddy :

```bash
sudo systemctl reload caddy
```

*(Pour éviter d'exposer PostgreSQL et Redis à l'extérieur, vérifiez votre pare-feu `ufw` — seuls les ports `22`, `80` et `443` doivent être ouverts au public.)*

#### 6. (Optionnel) Réinitialisation quotidienne de la démo publique

Pour garder une démo publique propre, ajoutez une tâche cron (`crontab -e`) :

```cron
0 4 * * * cd /chemin/vers/FeedbackIntelligencePlatform && docker compose exec -T web uv run --no-sync python manage.py seed_suggestions --reset >/dev/null 2>&1
```

---

## 3. Option 2 — Conteneur gratuit sans carte bancaire : Hugging Face Spaces

Idéal pour partager un lien de démo publique à **\$0 / mois** avec **16 Go de RAM / 2 vCPU** (palier gratuit Docker Space).

### Architecture recommandée

- **Compute IA + Web :** Hugging Face Space (SDK `Docker`, palier CPU Basic gratuit : 2 vCPU, **16 Go RAM**).
- **Base de données externe :** PostgreSQL managé avec `pgvector` (palier gratuit **Neon** ou **Supabase**).
- **Tâches IA :** exécution synchrone via `CELERY_TASK_ALWAYS_EAGER=True` (aucun serveur Redis requis ; la RAM du Space suffit largement).

### Adaptations mineures requises

1. **Port `7860` :** HF Spaces route le trafic HTTP vers le port `7860`. Lancez Gunicorn avec `--bind 0.0.0.0:7860 --workers 1 --threads 4 --timeout 180` (1 worker évite de dupliquer les modèles en RAM en mode eager).
2. **Utilisateur non-root (`UID 1000`) :** créez un utilisateur `user` (UID `1000`) dans votre `Dockerfile` Space et définissez `HF_HOME=/tmp/huggingface`.
3. **Variables / Secrets HF Space :**
   - `DATABASE_URL` : URL PostgreSQL (`?sslmode=require`) fournie par Neon/Supabase.
   - `SECRET_KEY` : clé secrète unique.
   - `DEBUG=False`
   - `ALLOWED_HOSTS=.hf.space,localhost,127.0.0.1`
   - `CSRF_TRUSTED_ORIGINS=https://*.hf.space`
   - `TRUST_PROXY_HEADERS=True`
   - `AI_MOCK_MODE=False`
   - `CELERY_TASK_ALWAYS_EAGER=True`
4. **Limites à connaître :** un Space gratuit se met en veille après ~48 h d'inactivité (le réveil prend 20–60 s). Vérifiez également que votre fournisseur Postgres externe propose PostgreSQL 18/19 (ou 16/17 — le code SQL/ORM et `pgvector` restent compatibles).

---

## 4. Option 3 — PaaS managé (Railway / Render / Coolify)

Si vous ne souhaitez pas administrer de VPS :

| Plateforme | Architecture | Coût estimé / mois | Points forts |
|------------|--------------|--------------------|--------------|
| **Railway** | Service `web` + `worker` (`--concurrency=1`) + plugin Postgres `pgvector` + Redis + volume `/cache/huggingface` | ~\$15–\$25 | Déploiement Git simple, facturation à l'usage. |
| **Render** | `web` Standard (2 Go) + Background Worker Standard (2 Go) + Render Postgres (`pgvector`) + Redis + Disk persistant | ~\$30–\$55 | Gestion managée complète, HTTPS auto. |
| **Coolify** (auto-hébergé sur VPS Hetzner) | Déploie directement `docker-compose.yml` avec UI web, logs et TLS | **~€4–5** (prix du VPS) | Meilleur compromis confort PaaS / prix VPS. |

---

## 5. Checklist sécurité & exploitation avant mise en ligne

- [ ] `DEBUG=False` et `SECRET_KEY` aléatoire unique (ne jamais laisser la valeur par défaut).
- [ ] `ALLOWED_HOSTS` restreint à votre domaine exact.
- [ ] `CSRF_TRUSTED_ORIGINS` renseigné avec `https://` et `TRUST_PROXY_HEADERS=True`.
- [ ] Mot de passe PostgreSQL fort ; ports `5432` et `6379` fermés au trafic internet public.
- [ ] Worker Celery limité à `--concurrency=1` (ou `2` max avec ≥ 6 Go RAM).
- [ ] Volume persistant monté sur `/cache/huggingface` pour éviter de retélécharger ~500 Mo à chaque redémarrage.
- [ ] `DEMO_MODE=False` en production interne (activez `DEMO_MODE=True` **uniquement** sur une démo publique/locale pour afficher le pré-remplissage en un clic sur `/login/`).
- [ ] Sur une démo publique, afficher clairement les identifiants de démonstration et éviter toute donnée RH réelle/confidentielle.
- [ ] Sauvegarde régulière de PostgreSQL 19 :
  ```bash
  docker compose exec -T db pg_dump -U fip_user fip_db > backup_fip_pg19.sql
  ```
