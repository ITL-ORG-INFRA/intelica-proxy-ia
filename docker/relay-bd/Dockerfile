# syntax=docker/dockerfile:1
#
# relay-bd: HAProxy en modo TCP, solo hacia SQL Server (D5).
#
#   docker build -f docker/relay-bd/Dockerfile -t relay-bd docker/relay-bd
#
# La imagen oficial ya corre como el usuario 'haproxy' (no root). El puerto
# 1433 esta por encima de 1024, asi que no hace falta ninguna capability.

ARG HAPROXY_IMAGEN=public.ecr.aws/docker/library/haproxy:3.0.31-alpine@sha256:7430e63d3052198b18a40665b59a5826bc428e8bceb0c561d82258149ef855ee
# La EC2 es t3 (x86_64): la imagen es amd64 aunque se construya en una Mac arm64.
FROM --platform=linux/amd64 ${HAPROXY_IMAGEN}
LABEL org.opencontainers.image.title="relay-bd" \
      org.opencontainers.image.source="https://github.com/ITL-ORG-INFRA/intelica-proxy-ia"
COPY haproxy.cfg /usr/local/etc/haproxy/haproxy.cfg
ENV DENVER_HOST=10.12.3.127 \
    DENVER_PUERTO=1433
EXPOSE 1433
# Valida la configuracion al construir: un error de sintaxis no llega a la EC2.
RUN haproxy -c -f /usr/local/etc/haproxy/haproxy.cfg
