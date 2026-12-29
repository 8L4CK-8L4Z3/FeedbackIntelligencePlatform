#!/usr/bin/env bash
set -euo pipefail

# Stop all Docker/Podman containers and host-side background processes
# belonging to Feedback Intelligence Platform (PulseRH).
#
# Flags:
#   -v, --volumes   Also remove Docker Compose named volumes (pgdata, redisdata, hf_cache).
#   -h, --help      Show this help message.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REMOVE_VOLUMES=false

for arg in "$@"; do
  case "$arg" in
    -v|--volumes) REMOVE_VOLUMES=true ;;
    -h|--help)
      echo "Usage: bash scripts/kill.sh [-v|--volumes]"
      echo "Stops all Feedback Intelligence Platform containers (Docker/Podman) and host processes."
      exit 0
      ;;
    *)
      echo "Option inconnue : $arg" >&2
      exit 1
      ;;
  esac
done

echo "=== [1/3] Arrêt des conteneurs Docker du projet ==="
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  COMPOSE_ARGS=(down --remove-orphans)
  if [ "$REMOVE_VOLUMES" = "true" ]; then
    COMPOSE_ARGS+=(-v)
    echo "Mode --volumes actif : les volumes Docker (pgdata, redisdata, hf_cache) seront supprimés."
  fi

  if [ -f docker-compose.yml ] || [ -f compose.yaml ]; then
    docker compose "${COMPOSE_ARGS[@]}"
  fi

  # Stop any lingering standalone project containers
  EXTRA_IDS="$(docker ps -q --filter 'name=^/feedbackintelligenceplatform-' --filter 'name=^/fip-pg19$' --filter 'name=^/fip-pg$' 2>/dev/null || true)"
  if [ -n "$EXTRA_IDS" ]; then
    echo "Arrêt des conteneurs résiduels : $EXTRA_IDS"
    # shellcheck disable=SC2086
    docker stop $EXTRA_IDS >/dev/null
  else
    echo "Aucun conteneur Docker résiduel du projet."
  fi
else
  echo "Docker non disponible ou daemon inactif (ignoré)."
fi

echo "=== [2/3] Arrêt des conteneurs Podman du projet ==="
if command -v podman >/dev/null 2>&1; then
  PODMAN_STOPPED=false
  for name in fip-pg19 fip-pg; do
    if podman ps --format '{{.Names}}' 2>/dev/null | grep -qx "$name"; then
      podman stop "$name" >/dev/null
      echo "Conteneur Podman arrêté : $name"
      PODMAN_STOPPED=true
    fi
  done
  if [ "$PODMAN_STOPPED" = "false" ]; then
    echo "Aucun conteneur Podman actif pour ce projet."
  fi
else
  echo "Podman non disponible (ignoré)."
fi

echo "=== [3/3] Arrêt des processus locaux du projet ==="
python3 - "$ROOT_DIR" "$$" "$PPID" <<'PY'
import os
import re
import signal
import sys
import time

root_dir = os.path.realpath(sys.argv[1])
self_pids = {int(sys.argv[2]), int(sys.argv[3]), os.getpid()}

# Walk up ancestors of this script so we never terminate our own shell chain.
def add_ancestors(pid: int) -> None:
    cur = pid
    seen = set()
    while cur > 1 and cur not in seen:
        seen.add(cur)
        self_pids.add(cur)
        try:
            with open(f"/proc/{cur}/stat", "r", encoding="utf-8") as f:
                stat = f.read()
            end_comm = stat.rfind(")")
            ppid = int(stat[end_comm + 2 :].split()[1])
            cur = ppid
        except Exception:
            break

add_ancestors(int(sys.argv[3]))

proc_name_re = re.compile(r"(python|uv|gunicorn|celery|tailwindcss|manage\.py)", re.IGNORECASE)
cmd_match_re = re.compile(r"(gunicorn\s+config\.wsgi:application|celery\s+-A\s+config)", re.IGNORECASE)

def find_matching_pids() -> list[tuple[int, str]]:
    matches: list[tuple[int, str]] = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid in self_pids:
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                raw = f.read()
            if not raw:
                continue
            cmdline = raw.replace(b"\x00", b" ").decode("utf-8", errors="ignore").strip()
        except Exception:
            continue

        # Never match kill.sh itself or unrelated shell wrappers inspecting it
        if "scripts/kill.sh" in cmdline or "kill.sh" == os.path.basename(cmdline):
            continue

        in_project_cwd = False
        try:
            cwd = os.path.realpath(f"/proc/{pid}/cwd")
            if cwd == root_dir or cwd.startswith(root_dir + os.sep):
                in_project_cwd = True
        except Exception:
            pass

        try:
            with open(f"/proc/{pid}/comm", "r", encoding="utf-8") as f:
                comm = f.read().strip()
        except Exception:
            comm = ""

        is_match = False
        if in_project_cwd and (proc_name_re.search(comm) or proc_name_re.search(cmdline)):
            is_match = True
        elif root_dir in cmdline and (proc_name_re.search(comm) or proc_name_re.search(cmdline)):
            is_match = True
        elif cmd_match_re.search(cmdline):
            is_match = True

        if is_match:
            matches.append((pid, cmdline))
    return matches

targets = find_matching_pids()
if not targets:
    print("Aucun processus local du projet en cours d'exécution.")
    sys.exit(0)

print(f"Envoi de SIGTERM à {len(targets)} processus :")
for pid, cmd in targets:
    print(f"  - PID {pid}: {cmd[:140]}")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError as e:
        print(f"    (permission refusée pour PID {pid}: {e})")

deadline = time.time() + 2.0
remaining = [pid for pid, _ in targets]
while remaining and time.time() < deadline:
    still_alive = []
    for pid in remaining:
        try:
            os.kill(pid, 0)
            still_alive.append(pid)
        except ProcessLookupError:
            pass
        except PermissionError:
            pass
    remaining = still_alive
    if remaining:
        time.sleep(0.2)

if remaining:
    print(f"Envoi de SIGKILL aux processus restants : {remaining}")
    for pid in remaining:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

print("Processus locaux arrêtés.")
PY

echo "=== Terminé : projet arrêté proprement ==="
