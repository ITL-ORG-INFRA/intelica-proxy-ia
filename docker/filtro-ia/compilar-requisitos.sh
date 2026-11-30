#!/usr/bin/env bash
# Recompila requirements*.txt con version exacta y hash, con el mismo Python
# de la imagen. Actualizar una dependencia es una decision: se corre a mano y
# el diff se revisa en el PR.
set -euo pipefail
cd "$(dirname "$0")"
imagen="$(sed -n 's/^ARG PYTHON_IMAGEN=//p' Dockerfile)"
docker run --rm -v "$PWD:/w" -w /w "$imagen" sh -c '
  pip install --quiet --disable-pip-version-check "pip-tools==7.7.0" &&
  pip-compile --quiet --generate-hashes --allow-unsafe --strip-extras --no-header -o requirements.txt requirements.in &&
  pip-compile --quiet --generate-hashes --allow-unsafe --strip-extras --no-header -o requirements-pruebas.txt requirements-pruebas.in'
