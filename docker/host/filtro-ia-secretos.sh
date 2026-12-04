#!/usr/bin/env bash
# Deja las credenciales del filtro en un tmpfs, al arrancar la EC2.
#
# Lo corre systemd (filtro-ia-secretos.service) como root, con el rol de la
# instancia, por el VPC endpoint de Secrets Manager. Los contenedores no
# necesitan IMDS: por eso la EC2 puede tener IMDSv2 con hop limit 1.
#
#   /run/filtro-ia/anthropic_api_key  10001:10001 0400  solo filtro-ia
#   /run/filtro-ia/filtro_token       10001:10000 0440  filtro-ia, canary y sfb
#   /run/filtro-ia/sfb_conexiones     10002:10002 0400  solo sfb-cat-ai
#
# El token interno sale del secreto SECRETO_TOKEN (estable: no cambia al
# reiniciar). Si ese secreto esta vacio o no tiene la forma esperada, se genera
# uno al azar en cada arranque, como antes. Para rotarlo: valor nuevo en el
# secreto y `systemctl restart filtro-ia-secretos docker`.
# Nunca se imprime un valor; si un secreto no tiene valor, se dice cual.
set -euo pipefail
# shellcheck source=/dev/null
source "${FILTRO_IA_ETC:-/etc/filtro-ia}/instancia.env"   # AWS_REGION, SECRETO_*

dir="${FILTRO_IA_RUN:-/run/filtro-ia}"
install -d -m 0750 -o root -g 10000 "$dir"
umask 077

escribir() {  # escribir <archivo> <uid> <gid> <modo>  (contenido por stdin)
  local tmp
  tmp="$(mktemp "$dir/.tmp.XXXXXX")"
  cat > "$tmp"
  chown "$2:$3" "$tmp"
  chmod "$4" "$tmp"
  mv -f "$tmp" "$dir/$1"
}

leer_secreto() {
  aws secretsmanager get-secret-value --region "$AWS_REGION" --secret-id "$1" \
    --query SecretString --output text 2>/dev/null
}

# Token interno: el del secreto, o 32 bytes al azar en hex (64 caracteres).
# servidor.py exige al menos 32 caracteres; aca se pide la forma exacta, que es
# la que genera `openssl rand -hex 32`, para que una copia con un espacio o un
# salto de linea no quede como token.
if [[ -n "${SECRETO_TOKEN:-}" ]] && valor="$(leer_secreto "$SECRETO_TOKEN")" && [[ "$valor" =~ ^[0-9a-f]{64}$ ]]; then
  printf '%s' "$valor" | escribir filtro_token 10001 10000 0440
  echo "token interno: el de $SECRETO_TOKEN"
else
  if [[ -n "${SECRETO_TOKEN:-}" ]]; then
    echo "AVISO: ${SECRETO_TOKEN} vacio o sin la forma de 64 hex; token interno al azar (cambia en cada arranque)" >&2
  fi
  od -An -tx1 -N32 /dev/urandom | tr -d ' \n' | escribir filtro_token 10001 10000 0440
  echo "token interno: al azar"
fi
unset valor

if valor="$(leer_secreto "$SECRETO_ANTHROPIC")" && [[ -n "$valor" && "$valor" != "None" ]]; then
  printf '%s' "$valor" | escribir anthropic_api_key 10001 10001 0400
else
  # Sin llave el filtro no arranca (Config la exige): falla cerrado.
  echo "AVISO: $SECRETO_ANTHROPIC no tiene valor todavia; filtro-ia no va a arrancar" >&2
  : | escribir anthropic_api_key 10001 10001 0400
fi
unset valor

if valor="$(leer_secreto "$SECRETO_SFB")" && [[ -n "$valor" && "$valor" != "None" ]]; then
  printf '%s' "$valor" | escribir sfb_conexiones 10002 10002 0400
else
  echo "AVISO: $SECRETO_SFB no tiene valor todavia; sfb-cat-ai no va a poder conectarse" >&2
  printf '{}' | escribir sfb_conexiones 10002 10002 0400
fi
unset valor

echo "credenciales listas en $dir"
