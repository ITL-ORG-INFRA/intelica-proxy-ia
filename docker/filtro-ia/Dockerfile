# syntax=docker/dockerfile:1
#
# Imagen del filtro sincrono filtro-ia. Se construye desde la raiz del repo:
#
#   docker build -f docker/filtro-ia/Dockerfile -t filtro-ia .
#   docker build -f docker/filtro-ia/Dockerfile --target pruebas .   # corre las pruebas
#
# - Base de ECR Public (copia oficial de Docker Hub), fijada por digest.
# - Dependencias con version exacta y hash (--require-hashes).
# - Los modulos de politica se copian del MISMO commit que empaqueta las
#   Lambdas, planos en /app/politicas. filtro_modulos_test.py lo comprueba.
# - Lleva su compose.yaml en /deploy: la imagen es el unico artefacto que se
#   despliega (docker/host/filtro-ia-desplegar.sh lo extrae de aca).
# - Usuario no root, sin secretos en capas: las credenciales llegan en runtime
#   como secrets del compose.

ARG PYTHON_IMAGEN=public.ecr.aws/docker/library/python:3.13.18-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

# La EC2 es t3 (x86_64): la imagen es amd64 aunque se construya en una Mac arm64.
FROM --platform=linux/amd64 ${PYTHON_IMAGEN} AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/politicas:/app
WORKDIR /app
COPY docker/filtro-ia/requirements.txt /tmp/requirements.txt
RUN pip install --require-hashes --no-deps -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt \
 && groupadd --gid 10000 filtro-ia-token \
 && useradd --uid 10001 --gid 10000 --no-create-home --shell /usr/sbin/nologin filtro

# Modulos reusados del proxy (filtro/__init__.py: MODULOS_REUSADOS)
COPY src/sanitizer/normalize.py src/sanitizer/detectors.py \
     src/sanitize.py src/detect.py src/policy.py \
     src/verifier/detection2.py src/common/logs.py src/canary/cases.py \
     /app/politicas/
COPY src/filtro /app/filtro
COPY docker/compose.yaml /deploy/compose.yaml

# ----------------------------------------------------------------------------
FROM base AS pruebas
COPY docker/filtro-ia/requirements-pruebas.txt /tmp/requirements-pruebas.txt
RUN pip install --require-hashes --no-deps -r /tmp/requirements-pruebas.txt
COPY src /repo/src
COPY tests /repo/tests
WORKDIR /repo
ENV FILTRO_DIR_POLITICAS=/app/politicas
USER 10001
RUN set -e; fallos=0; \
    for prueba in tests/filtro_politica_test.py tests/filtro_datos_personales_test.py \
                  tests/filtro_servidor_test.py tests/filtro_canary_test.py \
                  tests/filtro_contrato_sdk_test.py tests/filtro_modulos_test.py; do \
      echo "=============== $prueba"; \
      python "$prueba" > /tmp/salida.txt 2>&1 || fallos=$((fallos+1)); \
      grep -v '^{"level"' /tmp/salida.txt; \
    done; \
    test "$fallos" -eq 0

# ----------------------------------------------------------------------------
FROM base AS runtime
LABEL org.opencontainers.image.title="filtro-ia" \
      org.opencontainers.image.source="https://github.com/ITL-ORG-INFRA/intelica-proxy-ia"
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/salud', timeout=2).status == 200 else 1)"]
CMD ["python", "-m", "filtro.servidor"]
