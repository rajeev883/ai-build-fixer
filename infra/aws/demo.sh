#!/bin/bash
# Starts everything on the server: sudo /opt/build-fixer/infra/aws/demo.sh YOUR_SMEE_ADDRESS
set -euo pipefail

smee_address="${1:?Add your smee address}"
export HOME=/root PATH="$PATH:/usr/local/bin"
cd /opt/build-fixer
test -e /opt/build-fixer-is-ready || { echo "The setup is not finished. Wait a minute."; exit 1; }

# /run is in memory only, so the secrets are never written to the disk.
umask 077
secrets=/run/build-fixer
AWS_REGION="$(cat /opt/build-fixer-region)"
export AWS_REGION
mkdir -p "$secrets"
for name in env key; do
  aws ssm get-parameter --name "/build-fixer/$name" --with-decryption \
    --query Parameter.Value --output text > "$secrets/$name"
done
# The first line of a name counts, so the values from the PC must go.
sed -i -E '/^(GITHUB_APP_PRIVATE_KEY_PATH|DATABASE_URL|METRICS_URL|AUDIT_LOG_PATH)=/d' "$secrets/env"
{
  echo
  echo "GITHUB_APP_PRIVATE_KEY_PATH=$secrets/key"
  echo "DATABASE_URL=postgresql://build_fixer@127.0.0.1:5433/build_fixer"
} >> "$secrets/env"

kind get clusters | grep -qx build-fixer || \
  kind create cluster --config infra/kubernetes/cluster.yaml --wait 120s
kubectl apply -k infra/kubernetes
uv run --no-sync --env-file "$secrets/env" python scripts/kubernetes_secret.py | kubectl apply -f -
kubectl -n build-fixer rollout status statefulset/database --timeout=180s
kubectl -n build-fixer rollout status deployment/backend --timeout=180s

# Each program gets a name, so it can be watched with: journalctl -fu worker
start() {
  systemctl stop "$1" 2>/dev/null || true
  systemd-run --quiet --collect --unit="$1" --working-directory="$PWD" \
    --setenv=HOME=/root --setenv=PATH="$PATH" --property=Restart=on-failure \
    --property=RestartSec=5 "${@:2}"
}
start database-way kubectl -n build-fixer port-forward service/database 5433:5432
start messages npx --yes smee-client@3.1.1 --url "$smee_address" --target http://127.0.0.1:8001/webhook
start worker uv run --no-sync --env-file "$secrets/env" python -m build_fixer.backend.worker

echo "Everything is started. To watch the worker: sudo journalctl -fu worker"
