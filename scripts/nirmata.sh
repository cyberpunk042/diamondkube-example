#!/usr/bin/env bash
# Optional: installs the Nirmata agent, with nothing for it to do yet. See the README.
set -euo pipefail
cd "$(dirname "$0")/.."
. ./versions.env
helm upgrade --install nirmata-agent nirmata-agent --repo https://nirmata.github.io/kyverno-charts \
  --version "$NIRMATA_VERSION" --namespace nirmata --create-namespace \
  --values nirmata-values.yaml --wait --timeout 5m
kubectl get pods -n nirmata
