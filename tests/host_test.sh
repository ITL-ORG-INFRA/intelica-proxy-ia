#!/usr/bin/env bash
# Pruebas de los scripts del host (docker/host) sin la EC2: iptables, docker y
# aws son dobles que anotan lo que se les pide.
#
#   tests/host_test.sh
#
# Cubre el token interno leido de su secreto (filtro-ia-secretos) y dos fallas
# que aparecieron en el primer despliegue de dev (2026-12-01):
# - filtro-ia-red: el filtro tiene que poder consultar el DNS de la VPC antes
#   del corte a 10/8, o no resuelve api.anthropic.com.
# - filtro-ia-desplegar: la marca TAG_SFB=sin-desplegar no es un tag; leida
#   como tag, el segundo despliegue intentaba bajar sfb-cat-ai:sin-desplegar.
set -euo pipefail
cd "$(dirname "$0")/.."

fallos=0
ck() {  # ck <nombre> <condicion: comando>
  local nombre="$1"; shift
  if "$@"; then echo "  OK   $nombre"; else echo "  FALLA $nombre"; fallos=$((fallos + 1)); fi
}

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
bin="$tmp/bin"
mkdir -p "$bin"

# --- dobles ------------------------------------------------------------------
cat > "$bin/iptables" <<'EOF'
#!/usr/bin/env bash
echo "$*" >> "$REGISTRO"
[[ "${1:-}" == "-C" ]] && exit 1   # "la regla no esta": la agrega
exit 0
EOF
cat > "$bin/aws" <<'EOF'
#!/usr/bin/env bash
echo "aws $*" >> "$REGISTRO"
echo "clave-de-prueba"
EOF
cat > "$bin/docker" <<'EOF'
#!/usr/bin/env bash
echo "docker $*" >> "$REGISTRO"
case "$1" in
  login) cat >/dev/null ;;
  pull) [[ "$*" == *":sin-desplegar"* ]] && { echo "manifest unknown" >&2; exit 1; } ;;
  create) echo "cid-prueba" ;;
  cp) printf 'name: filtro-ia\n' > "${3}" ;;
  inspect) echo "healthy" ;;
  compose) [[ " $* " == *" ps -q "* ]] && echo "id-filtro" ;;
esac
exit 0
EOF
chmod +x "$bin"/*
export PATH="$bin:$PATH"

# --- filtro-ia-red -----------------------------------------------------------
echo "== filtro-ia-red =="
export REGISTRO="$tmp/red.log"
: > "$REGISTRO"
bash docker/host/filtro-ia-red.sh >/dev/null
reglas="$(grep '^-A DOCKER-USER' "$REGISTRO")"
linea() { { grep -nF -- "$1" <<<"$reglas" || true; } | head -1 | cut -d: -f1; }
dns_udp="$(linea '-s 172.30.11.10/32 -d 10.12.0.2/32 -p udp --dport 53 -j RETURN')"
dns_tcp="$(linea '-s 172.30.11.10/32 -d 10.12.0.2/32 -p tcp --dport 53 -j RETURN')"
corte_10="$(linea '-d 10.0.0.0/8 -j DROP')"
ck "el filtro puede consultar el DNS de la VPC por UDP" test -n "$dns_udp"
ck "y por TCP" test -n "$dns_tcp"
ck "las dos van antes del corte a 10/8" test "${dns_udp:-99}" -lt "${corte_10:-0}" -a "${dns_tcp:-99}" -lt "${corte_10:-0}"
ck "el DNS es solo para el filtro (relay y sfb no)" \
  test "$(grep -c -- '--dport 53' <<<"$reglas" || true)" -eq 2
ck "el relay sigue llegando solo a Denver:1433" \
  grep -qF -- '-s 172.30.11.20/32 -d 10.12.3.127/32 -p tcp --dport 1433 -j RETURN' <<<"$reglas"

# --- filtro-ia-desplegar -----------------------------------------------------
echo
echo "== filtro-ia-desplegar =="
etc="$tmp/etc"
mkdir -p "$etc"
cat > "$etc/instancia.env" <<'EOF'
AWS_REGION=eu-south-2
ECR=123456789012.dkr.ecr.eu-south-2.amazonaws.com
REPO_FILTRO=repo-filtro
REPO_RELAY=repo-relay
REPO_SFB=repo-sfb
LOG_GROUP=/aws/ec2/prueba
EOF
printf '#!/usr/bin/env bash\nexit 0\n' > "$tmp/red"
chmod +x "$tmp/red"
export FILTRO_IA_ETC="$etc" FILTRO_IA_RED="$tmp/red"

export REGISTRO="$tmp/desplegar1.log"
: > "$REGISTRO"
bash docker/host/filtro-ia-desplegar.sh --filtro aaa111 --relay aaa111 --modo ensayo >/dev/null
ck "primer despliegue sin sfb: deja la marca TAG_SFB=sin-desplegar" \
  grep -qx 'TAG_SFB=sin-desplegar' "$etc/filtro-ia.env"
ck "y no baja ninguna imagen de sfb" bash -c "! grep -q 'pull.*repo-sfb' '$REGISTRO'"

export REGISTRO="$tmp/desplegar2.log"
: > "$REGISTRO"
ck "segundo despliegue sin sfb: termina bien" \
  bash docker/host/filtro-ia-desplegar.sh --filtro bbb222 --relay bbb222
ck "no intenta bajar repo-sfb:sin-desplegar" bash -c "! grep -q 'repo-sfb:sin-desplegar' '$REGISTRO'"
ck "conserva el modo ensayo y la marca" \
  bash -c "grep -qx 'FILTRO_MODO=ensayo' '$etc/filtro-ia.env' && grep -qx 'TAG_SFB=sin-desplegar' '$etc/filtro-ia.env'"

export REGISTRO="$tmp/volver.log"
: > "$REGISTRO"
ck "--volver con la marca en el anterior: termina bien" \
  bash docker/host/filtro-ia-desplegar.sh --volver
ck "vuelve a aaa111" grep -qx 'TAG_FILTRO=aaa111' "$etc/filtro-ia.env"
ck "y tampoco baja repo-sfb:sin-desplegar" bash -c "! grep -q 'repo-sfb:sin-desplegar' '$REGISTRO'"

export REGISTRO="$tmp/sfb.log"
: > "$REGISTRO"
bash docker/host/filtro-ia-desplegar.sh --sfb ccc333 >/dev/null
ck "con --sfb baja esa imagen y la anota" \
  bash -c "grep -q 'pull --quiet .*repo-sfb:ccc333' '$REGISTRO' && grep -qx 'TAG_SFB=ccc333' '$etc/filtro-ia.env'"

# --- filtro-ia-secretos -------------------------------------------------------
# Sin root: install y chown son dobles; el CLI de AWS devuelve el valor de cada
# secreto segun su nombre (VALOR_TOKEN; "None" = secreto sin valor, como el CLI).
echo
echo "== filtro-ia-secretos =="
bin2="$tmp/bin-secretos"
mkdir -p "$bin2"
cat > "$bin2/aws" <<'EOF'
#!/usr/bin/env bash
case "$*" in
  *secreto-token*) printf '%s\n' "${VALOR_TOKEN:-None}" ;;
  *secreto-anthropic*) echo "sk-ant-prueba" ;;
  *secreto-sfb*) echo '{"FEE_INFERENCE_DB_CONNECTION_STRING":"x","FEE_INFERENCE_LEGACY_CONNECTION_STRING":"y"}' ;;
  *) echo None ;;
esac
EOF
cat > "$bin2/install" <<'EOF'
#!/usr/bin/env bash
mkdir -p "${@: -1}"
EOF
printf '#!/usr/bin/env bash\nexit 0\n' > "$bin2/chown"
chmod +x "$bin2"/*
etc2="$tmp/etc-secretos"
mkdir -p "$etc2"
cat > "$etc2/instancia.env" <<'EOF'
AWS_REGION=eu-south-2
SECRETO_ANTHROPIC=secreto-anthropic
SECRETO_SFB=secreto-sfb
SECRETO_TOKEN=secreto-token
EOF
token_fijo="$(printf 'a1%.0s' {1..32})"

secretos() {  # secretos <dir de salida> [VAR=valor...]: corre el script con los dobles
  local run="$1"; shift
  env "$@" PATH="$bin2:$PATH" FILTRO_IA_ETC="$etc2" FILTRO_IA_RUN="$run" \
    bash docker/host/filtro-ia-secretos.sh >"$run.out" 2>&1 || true
}

secretos "$tmp/run1" VALOR_TOKEN="$token_fijo"
ck "con valor en el secreto, el token es ese" \
  test "$(cat "$tmp/run1/filtro_token")" = "$token_fijo"
ck "y no imprime el valor" bash -c "! grep -q '$token_fijo' '$tmp/run1.out'"
secretos "$tmp/run1b" VALOR_TOKEN="$token_fijo"
ck "reiniciar no lo cambia" test "$(cat "$tmp/run1b/filtro_token")" = "$token_fijo"

secretos "$tmp/run2" VALOR_TOKEN=None
ck "secreto sin valor: token al azar de 64 hex" \
  grep -Eqx '[0-9a-f]{64}' "$tmp/run2/filtro_token"
ck "y lo avisa" grep -q 'AVISO: secreto-token' "$tmp/run2.out"
secretos "$tmp/run2b" VALOR_TOKEN=None
ck "al azar cambia en cada arranque" \
  bash -c "! cmp -s '$tmp/run2/filtro_token' '$tmp/run2b/filtro_token'"

secretos "$tmp/run3" VALOR_TOKEN="corto-y-con-espacios "
ck "valor sin la forma de 64 hex: no se usa, va al azar" \
  bash -c "grep -Eqx '[0-9a-f]{64}' '$tmp/run3/filtro_token' && grep -q 'AVISO: secreto-token' '$tmp/run3.out'"

grep -v '^SECRETO_TOKEN=' "$etc2/instancia.env" > "$etc2/viejo.env"
mv "$etc2/viejo.env" "$etc2/instancia.env"
secretos "$tmp/run4" VALOR_TOKEN="$token_fijo"
ck "EC2 sin SECRETO_TOKEN en instancia.env: al azar, sin aviso" \
  bash -c "grep -Eqx '[0-9a-f]{64}' '$tmp/run4/filtro_token' && ! grep -q AVISO '$tmp/run4.out' && ! grep -q '$token_fijo' '$tmp/run4/filtro_token'"
ck "las otras credenciales siguen igual" \
  bash -c "grep -q sk-ant-prueba '$tmp/run4/anthropic_api_key' && grep -q FEE_INFERENCE_DB '$tmp/run4/sfb_conexiones'"

echo
[[ $fallos -eq 0 ]] && echo "todo OK" || { echo "$fallos fallos"; exit 1; }
