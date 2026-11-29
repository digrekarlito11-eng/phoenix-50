#!/usr/bin/env bash
# ==============================================================================
# PHOENIX-50 — Installation rapide d'un Runner GitHub Actions Self-Hosted (Hors-US)
# Utile si les IP GitHub Actions US déclenchent HTTP 451 sur api.binance.com.
#
# Usage :
#   chmod +x scripts/setup_runner.sh
#   ./scripts/setup_runner.sh <GITHUB_REPO_URL> <RUNNER_REGISTRATION_TOKEN>
# ==============================================================================

set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <GITHUB_REPO_URL> <RUNNER_REGISTRATION_TOKEN>"
  echo "Exemple: $0 https://github.com/mon-compte/phoenix-50 AXXXXXXXXXXXXXX"
  exit 1
fi

REPO_URL="$1"
RUNNER_TOKEN="$2"
RUNNER_DIR="${HOME}/actions-runner-phoenix50"
RUNNER_VERSION="2.321.0"

echo "[1/4] Création du répertoire ${RUNNER_DIR}..."
mkdir -p "${RUNNER_DIR}"
cd "${RUNNER_DIR}"

echo "[2/4] Téléchargement du GitHub Actions Runner v${RUNNER_VERSION}..."
curl -o actions-runner-linux-x64.tar.gz -L \
  "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz"
tar xzf actions-runner-linux-x64.tar.gz
rm -f actions-runner-linux-x64.tar.gz

echo "[3/4] Configuration du runner pour ${REPO_URL}..."
./config.sh --url "${REPO_URL}" --token "${RUNNER_TOKEN}" --name "phoenix-50-eu-runner" --unattended

echo "[4/4] Installation et démarrage en service systemd..."
sudo ./svc.sh install
sudo ./svc.sh start

echo "Runner PHOENIX-50 opérationnel ! Pensez à changer 'runs-on: ubuntu-latest' par 'runs-on: self-hosted' dans .github/workflows/heartbeat.yml."
