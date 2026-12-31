#!/usr/bin/env bash
# Installs Kyverno, KubeArmor and Trivy Operator, and starts the shop's registry, with every version fixed.
set -euo pipefail
cd "$(dirname "$0")/.."
. ./versions.env

helm upgrade --install kyverno oci://ghcr.io/kyverno/charts/kyverno --version "$KYVERNO_CHART" \
  --namespace kyverno --create-namespace --wait --timeout 5m

helm upgrade --install kubearmor-operator kubearmor-operator --repo https://kubearmor.github.io/charts \
  --version "$KUBEARMOR_VERSION" --namespace kubearmor --create-namespace --wait --timeout 5m \
  --values kubearmor-values.yaml \
  --set kubearmorOperator.image.tag="$KUBEARMOR_VERSION" \
  --set kubearmor.images.kubearmor.tag="$KUBEARMOR_VERSION" \
  --set kubearmor.images.kubearmorInit.tag="$KUBEARMOR_VERSION" \
  --set kubearmor.images.kubearmorController.tag="$KUBEARMOR_VERSION" \
  --set kubearmor.images.kubearmorSnitch.tag="$KUBEARMOR_VERSION" \
  --set kubearmor.images.kubearmorOperator.tag="$KUBEARMOR_VERSION" \
  --set kubearmor.images.kubearmorRelay.tag="$KUBEARMOR_RELAY"

echo "Waiting for KubeArmor on every node…"
for _ in $(seq 60); do
  [ -n "$(kubectl get daemonset -n kubearmor -l kubearmor-app=kubearmor -o name)" ] && break
  sleep 5
done
# KubeArmor 1.7.8 switches itself off if it can't read its settings in its first minute, and then never ends.
# Kubernetes still calls it ready, so only its log tells. Then it needs a new start.
armor_works() {
  kubectl rollout status daemonset -n kubearmor -l kubearmor-app=kubearmor --timeout=5m
  for _ in $(seq 45); do
    log=$(kubectl logs -n kubearmor -l kubearmor-app=kubearmor -c kubearmor --tail=-1)
    case $log in
      *"Terminated KubeArmor"*) return 1 ;;
      *"informer caches synced successfully"*) return 0 ;;
    esac
    sleep 2
  done
  return 1
}
for try in 1 2 3; do
  if armor_works; then break; fi
  [ "$try" != 3 ] || { echo "KubeArmor doesn't start its work. See: kubectl logs -n kubearmor -l kubearmor-app=kubearmor" >&2; exit 1; }
  echo "KubeArmor gave up. Starting it again…"
  kubectl delete pod -n kubearmor -l kubearmor-app=kubearmor
done
for d in kubearmor-controller kubearmor-relay; do kubectl rollout status deployment/$d -n kubearmor --timeout=5m; done

helm upgrade --install trivy-operator trivy-operator --repo https://aquasecurity.github.io/helm-charts/ \
  --version "$TRIVY_OPERATOR_CHART" --namespace trivy-system --create-namespace --wait --timeout 5m --values trivy-values.yaml

echo "Starting the shop's registry, and putting its own image there…"
./scripts/registry.sh
./scripts/image.sh build
