#!/bin/sh
# Sustituto minimo de git dentro de la imagen de sfb-cat-ai.
#
# sfb registra en cada Run el commit con el que corrio (__main__._code_revision
# y extract._commit), y lo pide con:
#   git rev-parse --short=12 HEAD
#   git status --porcelain
# La imagen no lleva el historial (.git) ni git. Este script contesta solo esas
# dos preguntas, con el commit REAL de sfb con el que se construyo la imagen
# (SFB_REVISION, que fija construir.sh desde un checkout sin cambios). Cualquier
# otro uso de git falla a proposito.
set -eu
case "$*" in
  "rev-parse --short=12 HEAD") printf '%s\n' "${SFB_REVISION:?falta SFB_REVISION}" ;;
  "status --porcelain") : ;;
  *) echo "git no esta disponible en esta imagen (pedido: $*)" >&2; exit 1 ;;
esac
