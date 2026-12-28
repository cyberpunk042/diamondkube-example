#!/usr/bin/env bash
# Builds, signs or secretly replaces the image of checkout-api.
#   image.sh build     builds it and puts it in the shop's registry, without a
#                      signature. The first time, it also makes your key, in keys/
#   image.sh sign      signs it with that key
#   image.sh replace   what an attacker would do: puts another image behind the same version
#   image.sh restore   puts the real one back
set -euo pipefail
cd "$(dirname "$0")/.."
. ./versions.env
export GOBIN="$PWD/bin" PATH="$PWD/bin:$PATH" COSIGN_PASSWORD=""
image="$REGISTRY/shop/checkout-api" base=docker.io/library/python:3.15.3-slim
[ -x bin/crane ] || go install "github.com/google/go-containerregistry/cmd/crane@$CRANE_VERSION"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# push FILE TAG: puts FILE in the image as /app/app.py
push() {
  mkdir -p "$work/app"
  cp "$1" "$work/app/app.py"
  chmod 755 "$work/app" && chmod 644 "$work/app/app.py"
  tar -C "$work" --owner=0 --group=0 --mtime=@0 -cf "$work/layer.tar" app
  arch=$(uname -m | sed 's/x86_64/amd64/; s/aarch64/arm64/')
  crane append --platform "linux/$arch" --base "$base" --new_layer "$work/layer.tar" --new_tag "$image:$2" >/dev/null
}

case "${1:-}" in
  build)
    push shop/checkout-api/app.py 1.0
    crane tag "$image:1.0" real
    [ -x bin/cosign ] || { echo "Building cosign. This takes a few minutes the first time."; go install "github.com/sigstore/cosign/v3/cmd/cosign@$COSIGN_VERSION"; }
    # This key has no password, which is fine only for a demo.
    [ -f keys/cosign.key ] || { mkdir -p keys; cosign generate-key-pair --output-key-prefix keys/cosign; }
    ;;
  sign)
    # Signatures of a test image don't belong in Sigstore's public log.
    cosign sign --yes --key keys/cosign.key --tlog-upload=false --use-signing-config=false "$image@$(crane digest "$image:1.0")"
    ;;
  replace)
    echo 'print("not the app you built")' >"$work/evil.py"
    push "$work/evil.py" 1.0
    ;;
  restore) crane tag "$image:real" 1.0 ;;
  *) sed -n '2,7s/^# //p' "$0"; exit 1 ;;
esac
