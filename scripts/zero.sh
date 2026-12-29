#!/usr/bin/env bash
# Adds what only the last level needs: Istio, for the identity of each app, Prometheus, which
# notices when the watcher itself stops, and Kyverno's own standard policies. Run it after make stack.
set -euo pipefail
cd "$(dirname "$0")/.."
. ./versions.env

echo "Installing Istio in ambient mode, so no app gets an extra container…"
# K3s brings the Gateway API, which the front door uses.
for _ in $(seq 60); do kubectl get crd gateways.gateway.networking.k8s.io httproutes.gateway.networking.k8s.io >/dev/null 2>&1 && break; sleep 2; done
kubectl wait --for=condition=Established crd/gateways.gateway.networking.k8s.io crd/httproutes.gateway.networking.k8s.io --timeout=60s >/dev/null
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 6 --retry-delay 5 -o "$tmp/istio.tgz" "https://github.com/istio/istio/releases/download/$ISTIO_VERSION/istio-$ISTIO_VERSION-linux-amd64.tar.gz"
echo "$ISTIO_SHA256  $tmp/istio.tgz" | sha256sum -c - >/dev/null
tar -xzf "$tmp/istio.tgz" -C "$tmp"
istio() {
  helm upgrade --install "$1" "$tmp/istio-$ISTIO_VERSION/manifests/charts/$2" --namespace istio-system --create-namespace \
    --set global.platform=k3s --wait --timeout 5m "${@:3}"
}
istio istio-base base
istio istiod istio-control/istio-discovery --set profile=ambient --set gateways.seccompProfile.type=RuntimeDefault
istio istio-cni istio-cni --set profile=ambient
istio ztunnel ztunnel

echo "Installing Prometheus…"
helm upgrade --install mon oci://ghcr.io/prometheus-community/charts/kube-prometheus-stack --version "$PROMETHEUS_CHART" \
  --namespace monitoring --create-namespace --wait --timeout 8m --values prometheus-values.yaml

echo "Putting the shop into the mesh, and opening its front door…"
kubectl label --overwrite namespace payments batch data-eng frontend trivy-system monitoring istio.io/dataplane-mode=ambient
kubectl apply -f shop/door.yaml
kubectl wait --for=condition=Programmed gateway/door -n door --timeout=3m

echo "Installing Kyverno's own standard policies…"
# Istio and KubeArmor work on the node itself, which the standard doesn't allow. DiamondKube
# then allows Istio only what it needs.
helm upgrade --install kyverno-policies oci://ghcr.io/kyverno/charts/kyverno-policies --version "$KYVERNO_CHART" --namespace kyverno \
  --set podSecurityStandard=restricted --set validationFailureAction=Enforce --set 'vpolExclude.excludeNamespaces={istio-system,kubearmor}'
