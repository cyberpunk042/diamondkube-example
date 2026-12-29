#!/usr/bin/env bash
# Runs the shop's image registry on this machine, outside the cluster, as most companies do.
# It has no password, so anyone who can reach it can replace an image. That is one of the
# attacks. Don't use it for real. Stop it with: sudo systemctl stop diamondkube-registry
set -euo pipefail
cd "$(dirname "$0")/.."
. ./versions.env
[ -x bin/crane ] || GOBIN="$PWD/bin" go install "github.com/google/go-containerregistry/cmd/crane@$CRANE_VERSION"
sudo ip address replace "${REGISTRY%:*}/32" dev lo # an address that only this machine has
if ! systemctl is-active --quiet diamondkube-registry; then
  mkdir -p bin/registry
  sudo systemd-run --quiet --collect --unit=diamondkube-registry --uid="$(id -u)" --gid="$(id -g)" \
    "$PWD/bin/crane" registry serve --address "$REGISTRY" --disk "$PWD/bin/registry"
fi
for _ in $(seq 30); do curl -fsS "http://$REGISTRY/v2/" >/dev/null 2>&1 && exit; sleep 1; done
echo "The registry doesn't answer. See: sudo journalctl -u diamondkube-registry"
exit 1
