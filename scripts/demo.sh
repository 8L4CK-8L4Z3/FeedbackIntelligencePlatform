#!/usr/bin/env bash
set -euo pipefail

# One-command demo setup & launcher for Feedback Intelligence Platform (PulseRH).
# Automatically detects Docker or Podman for PostgreSQL 19 + pgvector.
#
# Flags:
#   --setup-only   Prepare DB, venv, assets, migrations & seed without starting Gunicorn.
#   --reset        Re-seed the database cleanly (wipes existing suggestions/votes/groups).
#   --real-ai      Run with AI_MOCK_MODE=False (downloads Hugging Face models into HF_HOME).

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

SETUP_ONLY=false
RESET_SEED=false
AI_MOCK_MODE="${AI_MOCK_MODE:-True}"
PORT="${PORT:-8000}"
CONTAINER_NAME="fip-pg19"
PG_IMAGE="docker.io/pgvector/pgvector:pg19"

for arg in "$@"; do
  case "$arg" in
    --setup-only) SETUP_ONLY=true ;;
    --reset) RESET_SEED=true ;;
    --real-ai) AI_MOCK_MODE=false ;;
    -h|--help)
      echo "Usage: bash scripts/demo.sh [--setup-only] [--reset] [--real-ai]"
      exit 0
      ;;
    *)
      echo "Option inconnue : $arg" >&2
      exit 1
      ;;
  esac
done

# Normalize boolean casing for Django env parser
if [ "$AI_MOCK_MODE" = "false" ] || [ "$AI_MOCK_MODE" = "False" ] || [ "$AI_MOCK_MODE" = "0" ]; then
  AI_MOCK_MODE="False"
else
  AI_MOCK_MODE="True"
fi

echo "=== [1/7] Vérification du fichier .env ==="
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Créé .env depuis .env.example"
else
  echo ".env déjà présent"
fi

DB_USER="${POSTGRES_USER:-fip_user}"
DB_PASS="${POSTGRES_PASSWORD:-fip_pass}"
DB_NAME="${POSTGRES_DB:-fip_db}"
DB_HOST="127.0.0.1"
DB_PORT="${POSTGRES_PORT:-5432}"
export DATABASE_URL="postgresql://${DB_USER}:${DB_PASS}@${DB_HOST}:${DB_PORT}/${DB_NAME}"
export AI_MOCK_MODE
export DEMO_MODE=True
export CELERY_TASK_ALWAYS_EAGER=True
export HF_HOME="${ROOT_DIR}/.hf_cache"
mkdir -p "$HF_HOME"

echo "=== [2/7] Détection du runtime conteneur (Docker / Podman) ==="
RUNTIME=""
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1 && docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
  RUNTIME="docker"
elif command -v podman >/dev/null 2>&1 && podman ps -a --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
  RUNTIME="podman"
elif command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  RUNTIME="docker"
elif command -v podman >/dev/null 2>&1; then
  RUNTIME="podman"
else
  echo "ERREUR : Ni Docker (daemon actif) ni Podman n'est disponible." >&2
  exit 1
fi
echo "Runtime détecté : $RUNTIME"

echo "=== [3/7] Démarrage de PostgreSQL 19 + pgvector ($CONTAINER_NAME) ==="
if $RUNTIME ps --format '{{.Names}}' | grep -qx "fip-pg"; then
  echo "Arrêt du conteneur hérité fip-pg (PostgreSQL 16) pour éviter un conflit de port..."
  $RUNTIME stop fip-pg >/dev/null 2>&1 || true
fi
if $RUNTIME ps -a --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
  if ! $RUNTIME ps --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
    $RUNTIME start "$CONTAINER_NAME" >/dev/null
    echo "Conteneur $CONTAINER_NAME démarré."
  else
    echo "Conteneur $CONTAINER_NAME déjà en cours d'exécution."
  fi
else
  $RUNTIME run -d --name "$CONTAINER_NAME" \
    -e "POSTGRES_USER=${DB_USER}" \
    -e "POSTGRES_PASSWORD=${DB_PASS}" \
    -e "POSTGRES_DB=${DB_NAME}" \
    -p "${DB_HOST}:${DB_PORT}:5432" \
    "$PG_IMAGE" >/dev/null
  echo "Conteneur $CONTAINER_NAME créé et démarré."
fi

echo -n "Attente de PostgreSQL..."
READY=false
for _ in $(seq 1 30); do
  if $RUNTIME exec "$CONTAINER_NAME" pg_isready -U "$DB_USER" -d "$DB_NAME" >/dev/null 2>&1; then
    READY=true
    break
  fi
  echo -n "."
  sleep 1
done
echo ""
if [ "$READY" != "true" ]; then
  echo "ERREUR : PostgreSQL n'a pas répondu à temps." >&2
  exit 1
fi

echo "=== [4/7] Synchronisation des dépendances Python (uv) ==="
if ! command -v uv >/dev/null 2>&1; then
  echo "ERREUR : 'uv' est requis (https://docs.astral.sh/uv/)." >&2
  exit 1
fi
uv sync --frozen --python 3.12

echo "=== [5/7] Compilation Tailwind CSS & fichiers statiques ==="
uv run python manage.py tailwind build
uv run python manage.py collectstatic --noinput

echo "=== [6/7] Application des migrations PostgreSQL ==="
uv run python manage.py migrate --noinput

echo "=== [7/7] Initialisation des données de démonstration ==="
if [ "$RESET_SEED" = "true" ]; then
  uv run python manage.py seed_suggestions --reset
else
  uv run python manage.py seed_suggestions
fi

echo ""
echo "================================================================="
echo "  Feedback Intelligence Platform (PulseRH) prêt !"
echo "  Base de données : ${DATABASE_URL}"
echo "  Mode IA         : AI_MOCK_MODE=${AI_MOCK_MODE}"
echo "-----------------------------------------------------------------"
echo "  Comptes de démonstration :"
echo "    Administrateur : admin   / Admin1234!  (ADM-001)"
echo "    Responsable RH : rh      / Rh123456!   (RH-001)"
echo "    Employé        : employe / Employe123! (EMP-042)"
echo "================================================================="

if [ "$SETUP_ONLY" = "true" ]; then
  echo "Mode --setup-only terminé (serveur non démarré)."
  exit 0
fi

# Pick free port: default 8000, fallback to 8010 if already bound
check_port() {
  python3 -c "import socket, sys; s = socket.socket(); s.settimeout(0.2); err = s.connect_ex(('127.0.0.1', int(sys.argv[1]))); s.close(); sys.exit(0 if err != 0 else 1)" "$1"
}

if ! check_port "$PORT"; then
  echo "Le port $PORT est déjà occupé — bascule automatique vers le port 8010."
  PORT=8010
fi

echo ""
echo "Démarrage de Gunicorn sur http://127.0.0.1:${PORT} (Ctrl+C pour arrêter)"
exec uv run gunicorn config.wsgi:application --bind "127.0.0.1:${PORT}" --workers 2
