#!/usr/bin/env bash
# Installs Kyverno, KubeArmor, Trivy Operator and a registry, with every version fixed.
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
kubectl rollout status daemonset -n kubearmor -l kubearmor-app=kubearmor --timeout=5m
for d in kubearmor-controller kubearmor-relay; do kubectl rollout status deployment/$d -n kubearmor --timeout=5m; done

helm upgrade --install trivy-operator trivy-operator --repo https://aquasecurity.github.io/helm-charts/ \
  --version "$TRIVY_OPERATOR_CHART" --namespace trivy-system --create-namespace --wait --timeout 5m --values trivy-values.yaml

echo "Starting the shop's registry, and putting its own image there…"
kubectl apply -f registry/registry.yaml
kubectl rollout status deployment/registry -n kube-system --timeout=3m
./scripts/image.sh build
