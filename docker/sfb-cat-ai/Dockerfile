# syntax=docker/dockerfile:1
#
# Imagen de sfb-cat-ai para correr en la EC2 del filtro, detras de filtro-ia.
#
# El codigo es el de un checkout de sfb-cat-ai (org ITL-ORG-FEES): ese es el
# contexto de construccion. Este Dockerfile y entrada.py viven en
# intelica-proxy-ia y entran como un contexto con nombre:
#
#   docker/sfb-cat-ai/construir.sh /ruta/a/sfb-cat-ai
#
# (D8 del plan sigue abierta: si el dueno de sfb prefiere que su CI construya
# la imagen, este archivo se mueve alla tal cual.)
#
# - Python 3.12 (sfb pide ==3.12.*), base de ECR Public fijada por digest.
# - Dependencias desde uv.lock con --frozen: las mismas versiones que en local,
#   anthropic 1.5.0 incluido (el contrato que prueba filtro_contrato_sdk_test.py).
# - ODBC Driver 18 del repo de Microsoft, version fijada. En Linux no hay
#   Trusted_Connection: la cadena usa un login SQL (secreto sfb_conexiones).
# - Usuario no root (10002), en el grupo 10000 para leer el token interno.

ARG PYTHON_IMAGEN=public.ecr.aws/docker/library/python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ARG MSODBCSQL_VERSION=18.7.2.1-1
ARG UV_VERSION=0.13.10

# La EC2 es t3 (x86_64) y el repo de Microsoft es solo amd64.
FROM --platform=linux/amd64 ${PYTHON_IMAGEN}
ARG MSODBCSQL_VERSION
ARG UV_VERSION
# Commit de sfb con el que se construye (construir.sh). sfb lo registra en cada
# Run a traves de git-revision.sh.
ARG SFB_REVISION
RUN test -n "${SFB_REVISION}" || { echo "falta --build-arg SFB_REVISION (usar construir.sh)"; exit 1; }
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_COMPILE_BYTECODE=0 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/sfb/.venv

# ODBC Driver 18 + unixODBC. La llave de Microsoft se guarda en un keyring
# propio y el repo solo vale para los paquetes firmados con ella.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl gnupg; \
    curl -fsSL https://packages.microsoft.com/keys/microsoft.asc \
      | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg; \
    echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" \
      > /etc/apt/sources.list.d/mssql-release.list; \
    apt-get update; \
    ACCEPT_EULA=Y apt-get install -y --no-install-recommends "msodbcsql18=${MSODBCSQL_VERSION}" unixodbc; \
    apt-get purge -y --auto-remove curl gnupg; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /opt/sfb
RUN pip install "uv==${UV_VERSION}"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY prompt ./prompt
COPY sql ./sql
COPY queries ./queries
# Editable a proposito: sfb ubica prompt/, sql/ y .scratch/ relativo al repo
# (Path(__file__).parents[2]), asi que el paquete tiene que quedar en /opt/sfb/src.
RUN uv sync --frozen --no-dev \
 && pip uninstall -y uv \
 && groupadd --gid 10000 filtro-ia-token \
 && useradd --uid 10002 --gid 10000 --no-create-home --shell /usr/sbin/nologin sfb \
 && mkdir -p /datos /opt/sfb/.scratch && chown 10002:10000 /datos /opt/sfb/.scratch

COPY --from=filtro entrada.py /opt/entrada.py
COPY --from=filtro --chmod=0755 git-revision.sh /usr/local/bin/git

ENV PATH=/opt/sfb/.venv/bin:$PATH \
    SFB_REVISION=${SFB_REVISION} \
    FEE_INFERENCE_SNIPPETS_DIR=/datos/snippets \
    FEE_INFERENCE_GUIDES_DIR=/datos/guias \
    FEE_INFERENCE_EXTRACT_LOG_DIR=/datos/logs
USER 10002
WORKDIR /datos
ENTRYPOINT ["python", "/opt/entrada.py"]
CMD ["--help"]
