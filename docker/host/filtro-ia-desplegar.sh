#!/usr/bin/env bash
# Despliega una version del filtro (y opcionalmente del relay y de sfb) en la EC2.
#
#   sudo filtro-ia-desplegar --filtro <tag> [--relay <tag>] [--sfb <tag>] [--modo ensayo|aplicar]
#   sudo filtro-ia-desplegar --estado
#   sudo filtro-ia-desplegar --volver          # vuelve a los tags anteriores
#
# Se corre por SSM (Session Manager o Run Command con AWS-RunShellScript).
# Lo que no se pasa se queda como estaba. El primer despliegue arranca en
# modo ensayo: pasar a aplicar es una decision explicita (--modo aplicar),
# despues del ensayo T6.
#
# Pasos: login en ECR con el rol de la instancia -> pull -> extrae el compose
# de la imagen del filtro (mismo commit) -> escribe filtro-ia.env -> compose up
# -> espera healthy -> corre el canary una vez.
set -euo pipefail
# Las dos rutas se pueden cambiar solo para tests/host_test.sh. Corre como root
# (sudo o SSM), y sudo limpia el entorno.
ETC="${FILTRO_IA_ETC:-/etc/filtro-ia}"
RED="${FILTRO_IA_RED:-/usr/local/sbin/filtro-ia-red}"
# shellcheck source=/dev/null
source "$ETC/instancia.env"   # AWS_REGION ECR REPO_FILTRO REPO_RELAY REPO_SFB LOG_GROUP

ENV_ACTUAL="$ETC/filtro-ia.env"
ENV_ANTERIOR="$ETC/filtro-ia.env.anterior"
COMPOSE="$ETC/compose.yaml"

leer() {  # leer <variable> <archivo>
  [[ -f "$2" ]] && sed -n "s/^$1=//p" "$2" | tail -1 || true
}

compose() {
  docker compose -f "$COMPOSE" --env-file "$ENV_ACTUAL" "$@"
}

if [[ "${1:-}" == "--estado" ]]; then
  [[ -f "$ENV_ACTUAL" ]] && grep -E '^(TAG_|FILTRO_MODO)' "$ENV_ACTUAL" || echo "sin desplegar"
  [[ -f "$COMPOSE" ]] && compose ps
  exit 0
fi

tag_filtro="$(leer TAG_FILTRO "$ENV_ACTUAL")"
tag_relay="$(leer TAG_RELAY "$ENV_ACTUAL")"
tag_sfb="$(leer TAG_SFB "$ENV_ACTUAL")"
modo="$(leer FILTRO_MODO "$ENV_ACTUAL")"

if [[ "${1:-}" == "--volver" ]]; then
  [[ -f "$ENV_ANTERIOR" ]] || { echo "no hay despliegue anterior" >&2; exit 1; }
  tag_filtro="$(leer TAG_FILTRO "$ENV_ANTERIOR")"
  tag_relay="$(leer TAG_RELAY "$ENV_ANTERIOR")"
  tag_sfb="$(leer TAG_SFB "$ENV_ANTERIOR")"
  modo="$(leer FILTRO_MODO "$ENV_ANTERIOR")"
  shift
fi

# 'sin-desplegar' es la marca que se escribe abajo cuando sfb no tiene imagen:
# no es un tag. Leida como tag, el pull de sfb fallaba en el segundo despliegue.
if [[ "$tag_sfb" == "sin-desplegar" ]]; then tag_sfb=""; fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --filtro) tag_filtro="$2"; shift 2 ;;
    --relay)  tag_relay="$2";  shift 2 ;;
    --sfb)    tag_sfb="$2";    shift 2 ;;
    --modo)   modo="$2";       shift 2 ;;
    *) echo "opcion desconocida: $1" >&2; exit 2 ;;
  esac
done

[[ -n "$tag_filtro" && -n "$tag_relay" ]] || { echo "faltan --filtro y --relay (primer despliegue)" >&2; exit 2; }
modo="${modo:-ensayo}"
[[ "$modo" == "ensayo" || "$modo" == "aplicar" ]] || { echo "--modo es ensayo o aplicar" >&2; exit 2; }
for t in "$tag_filtro" "$tag_relay" "${tag_sfb:-x}"; do
  [[ "$t" =~ ^[A-Za-z0-9._-]{1,128}$ ]] || { echo "tag invalido: $t" >&2; exit 2; }
done

aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$ECR" >/dev/null

docker pull --quiet "$ECR/$REPO_FILTRO:$tag_filtro"
docker pull --quiet "$ECR/$REPO_RELAY:$tag_relay"
[[ -n "$tag_sfb" ]] && docker pull --quiet "$ECR/$REPO_SFB:$tag_sfb"

# El compose sale de la misma imagen del filtro.
cid="$(docker create --network none "$ECR/$REPO_FILTRO:$tag_filtro")"  # sin docker0 (daemon.json)
docker cp "$cid:/deploy/compose.yaml" "$COMPOSE.nuevo"
docker rm "$cid" >/dev/null
mv -f "$COMPOSE.nuevo" "$COMPOSE"

[[ -f "$ENV_ACTUAL" ]] && cp -f "$ENV_ACTUAL" "$ENV_ANTERIOR"
cat > "$ENV_ACTUAL.nuevo" <<ENV
AWS_REGION=$AWS_REGION
LOG_GROUP=$LOG_GROUP
ECR=$ECR
REPO_FILTRO=$REPO_FILTRO
REPO_RELAY=$REPO_RELAY
REPO_SFB=$REPO_SFB
TAG_FILTRO=$tag_filtro
TAG_RELAY=$tag_relay
TAG_SFB=${tag_sfb:-sin-desplegar}
FILTRO_MODO=$modo
ENV
mv -f "$ENV_ACTUAL.nuevo" "$ENV_ACTUAL"

"$RED"
compose up -d --remove-orphans filtro-ia relay-bd

for _ in $(seq 1 30); do
  estado="$(docker inspect -f '{{.State.Health.Status}}' "$(compose ps -q filtro-ia)" 2>/dev/null || echo desconocido)"
  [[ "$estado" == "healthy" ]] && break
  sleep 2
done
if [[ "$estado" != "healthy" ]]; then
  echo "filtro-ia no quedo healthy ($estado). Logs en CloudWatch: $LOG_GROUP" >&2
  echo "Para volver: sudo filtro-ia-desplegar --volver" >&2
  exit 1
fi

echo "filtro-ia $tag_filtro ($modo) y relay-bd $tag_relay arriba. Canary:"
if compose --profile canary run --rm canary >/dev/null; then
  echo "canary OK"
else
  echo "CANARY FALLO: revisar los eventos canary_caso en $LOG_GROUP" >&2
  exit 1
fi
