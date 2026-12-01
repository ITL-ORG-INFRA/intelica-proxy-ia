#!/usr/bin/env bash
# Construye la imagen de sfb-cat-ai desde un checkout limpio de sfb.
#
#   docker/sfb-cat-ai/construir.sh /ruta/a/sfb-cat-ai [repo-ecr]
#
# - Se niega si el checkout tiene cambios sin commitear: el tag de la imagen y
#   la revision que sfb registra en cada Run tienen que decir lo que corrio.
# - Tag = commit corto de sfb (12). La ECR es inmutable: un tag no se repite.
# - Con repo-ecr (p.ej. 891376942769.dkr.ecr.eu-south-2.amazonaws.com/itl-0003-proxy-ia-dev-ecr-sfb-cat-ai-03)
#   ademas la etiqueta con ese nombre; el push lo hace quien la construye.
set -euo pipefail
cd "$(dirname "$0")/../.."

sfb="${1:?uso: construir.sh /ruta/a/sfb-cat-ai [repo-ecr]}"
repo="${2:-sfb-cat-ai}"

if [[ -n "$(git -C "$sfb" status --porcelain)" ]]; then
  echo "el checkout de sfb tiene cambios sin commitear; commitear o descartar antes de construir" >&2
  exit 1
fi
revision="$(git -C "$sfb" rev-parse --short=12 HEAD)"

# --provenance/--sbom=false: un solo manifiesto con tag (ver .github/workflows/filtro.yml)
docker build --provenance=false --sbom=false \
  -f docker/sfb-cat-ai/Dockerfile \
  --build-context filtro=docker/sfb-cat-ai \
  --build-arg "SFB_REVISION=${revision}" \
  -t "${repo}:${revision}" \
  "$sfb"

echo "imagen: ${repo}:${revision}"
