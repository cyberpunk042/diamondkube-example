#!/usr/bin/env bash
# Builds, signs or secretly replaces the images of the shop.
#   image.sh build     builds checkout-api and puts it in the shop's registry, without a
#                      signature. The first time, it also makes your key, in keys/
#   image.sh sign      signs it with that key
#   image.sh all       for make zero-trust: builds legacy-worker, copies the images that others
#                      made to the shop's registry, and signs every one of them
#   image.sh replace   what an attacker would do: puts another image behind the same version
#   image.sh restore   puts the real one back
set -euo pipefail
cd "$(dirname "$0")/.."
. ./versions.env
export GOBIN="$PWD/bin" PATH="$PWD/bin:$PATH" COSIGN_PASSWORD=""
shop="$REGISTRY/shop" image="$REGISTRY/shop/checkout-api" base=docker.io/library/python:3.15.3-slim
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# push FILE IMAGE: makes an image of Python with FILE in it, as /app/app.py
push() {
  mkdir -p "$work/app"
  cp "$1" "$work/app/app.py"
  chmod 755 "$work/app" && chmod 644 "$work/app/app.py"
  tar -C "$work" --owner=0 --group=0 --mtime=@0 -cf "$work/layer.tar" app
  arch=$(uname -m | sed 's/x86_64/amd64/; s/aarch64/arm64/')
  crane append --platform "linux/$arch" --base "$base" --new_layer "$work/layer.tar" --new_tag "$2" >/dev/null
}

# Signatures of a test image don't belong in Sigstore's public log.
sign() { cosign sign --yes --key keys/cosign.key --tlog-upload=false --use-signing-config=false "${1%:*}@$(crane digest "$1")"; }

# copy FROM TO: says nothing, unless it fails
copy() { crane copy "$1" "$2" 2>"$work/copy.log" || { cat "$work/copy.log"; exit 1; }; }

case "${1:-}" in
  build)
    push shop/checkout-api/app.py "$image:1.0"
    crane tag "$image:1.0" real
    [ -x bin/cosign ] || { echo "Building cosign. This takes a few minutes the first time."; go install "github.com/sigstore/cosign/v3/cmd/cosign@$COSIGN_VERSION"; }
    # This key has no password, which is fine only for a demo.
    [ -f keys/cosign.key ] || { mkdir -p keys; cosign generate-key-pair --output-key-prefix keys/cosign; }
    ;;
  sign) sign "$image:1.0" ;;
  all)
    push shop/legacy-worker/app.py "$shop/legacy-worker:2.0"
    copy docker.io/nginxinc/nginx-unprivileged:1.25.5-alpine "$shop/storefront:1.25.5-alpine"
    copy docker.io/library/busybox:1.38.0 "$shop/busybox:1.38.0"
    for i in checkout-api:1.0 legacy-worker:2.0 storefront:1.25.5-alpine busybox:1.38.0; do sign "$shop/$i"; done
    ;;
  replace)
    echo 'print("not the app you built")' >"$work/evil.py"
    push "$work/evil.py" "$image:1.0"
    ;;
  restore) crane tag "$image:real" 1.0 ;;
  *) sed -n '2,9s/^# //p' "$0"; exit 1 ;;
esac
