#!/usr/bin/env bash
# Test deploy to a Home Assistant host over SSH. Users install through the
# add-on store instead (see the README).
#
#   ./deploy.sh            copy the code into the running add-on container
#                          and restart it (seconds, not minutes)
#   ./deploy.sh --install  copy the add-on into /addons on the host and
#                          (re)build it as a local add-on; needed once, and
#                          again after a change to the Dockerfile or
#                          requirements.txt
#
# A deploy without --install lives in the container's writable layer only: the
# next rebuild or update of the add-on replaces it.
#
# Configure in .env (template: .env.example).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "$root/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  . "$root/.env"
  set +a
fi

HA_HOST="${HA_HOST:?HA_HOST is not set - see .env.example}"
SSH_USER="${SSH_USER:-root}"
SSH_PORT="${SSH_PORT:-22}"
SLUG="${SLUG:-local_{{slug}}}"
APP_PATH=/opt/{{slug}}
addon="$root/{{slug}}"

remote() { ssh -p "$SSH_PORT" "$SSH_USER@$HA_HOST" "$@"; }

if [[ "${1:-}" == "--install" ]]; then
  echo "[1/2] Copying the add-on to /addons/{{slug}}"
  tar -C "$addon" -czf - --exclude=__pycache__ . |
    remote "rm -rf /addons/{{slug}} && mkdir -p /addons/{{slug}} && tar -xzf - -C /addons/{{slug}}"
  echo "[2/2] Building and starting the add-on (takes a few minutes)"
  remote "ha store reload >/dev/null
    if ha apps info $SLUG --raw-json 2>/dev/null | grep -q '\"version\":\"'; then
      ha apps rebuild $SLUG
    else
      ha apps install $SLUG
    fi
    ha apps start $SLUG || true"
  echo "Done."
  exit 0
fi

# Home Assistant names the container app_<slug>; older versions addon_<slug>.
container="$(remote "docker ps --format '{{.Names}}'" |
  grep -E "^(app|addon)_${SLUG}\$" || true)"
if [[ -z "$container" ]]; then
  echo "The add-on is not running - install it first: ./deploy.sh --install" >&2
  exit 1
fi
echo "[1/2] Copying code into $container"
# docker cp, not a tar inside the container: the add-on's AppArmor profile
# keeps anything running in it from writing to its own code.
tar -C "$addon" -cf - --exclude=__pycache__ app | remote "docker cp - $container:$APP_PATH"

echo "[2/2] Restarting"
remote "docker restart $container >/dev/null"
echo "Done."
