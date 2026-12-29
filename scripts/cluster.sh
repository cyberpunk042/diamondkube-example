#!/usr/bin/env bash
# Installs a single-node k3s cluster on this Linux machine. Use a machine you can throw away.
set -euo pipefail
cd "$(dirname "$0")/.."
. ./versions.env
# Lets the node download images from the shop's own registry, which has no HTTPS.
config=/etc/rancher/k3s/registries.yaml
want="mirrors: {\"$REGISTRY\": {endpoint: [\"http://$REGISTRY\"]}}"
if [ -e "$config" ] && [ "$(sudo cat "$config")" != "$want" ]; then
  echo "$config already exists with other settings. Use a machine you can throw away."
  exit 1
fi
sudo mkdir -p "$(dirname "$config")"
echo "$want" | sudo tee "$config" >/dev/null
script=$(mktemp)
trap 'rm -f "$script"' EXIT
curl -fsSL --retry 5 --retry-delay 3 "https://raw.githubusercontent.com/k3s-io/k3s/${K3S_VERSION/+/%2B}/install.sh" -o "$script"
# K3s encrypts every secret before it stores it, from the first one on.
sudo INSTALL_K3S_VERSION="$K3S_VERSION" INSTALL_K3S_EXEC="--disable=traefik,servicelb --secrets-encryption" sh "$script"
umask 077
mkdir -p "$HOME/.kube"
if [ -e "$HOME/.kube/config" ]; then
  out="$HOME/.kube/diamondkube-example"
  echo "You already have a kubeconfig. Run: export KUBECONFIG=$out"
else
  out="$HOME/.kube/config"
fi
sudo cat /etc/rancher/k3s/k3s.yaml >"$out"
export KUBECONFIG="$out"
for _ in $(seq 60); do kubectl get nodes 2>/dev/null | grep -q ' Ready' && break; sleep 2; done
kubectl wait --for=condition=Ready node --all --timeout=60s
