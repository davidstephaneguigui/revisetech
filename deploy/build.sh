#!/bin/sh
set -eu

cd "$(dirname "$0")/.."

revision="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"

exec podman build \
    --format docker \
    --build-arg "GIT_SHA=${revision}" \
    -f deploy/Containerfile \
    -t localhost/revisetech:local \
    .
