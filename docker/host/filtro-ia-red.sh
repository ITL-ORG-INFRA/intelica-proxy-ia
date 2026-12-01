#!/usr/bin/env bash
# Aislamiento de red dentro de la EC2 (plan §3.3). Idempotente.
#
# Por que hace falta: SSM y ECR no tienen VPC endpoint en portal-dev, asi que
# el SG deja 443 a 0.0.0.0/0, y la subred privada enruta por el TGW a otras
# VPC (entre ellas 10.13.0.0/16, interchange-prod, donde esta el CDE). El SG
# solo no alcanza; se completa aca.
#
# Host (cadena FILTRO-IA-SALIDA, desde OUTPUT):
#   - a la VPC propia (10.12.0.0/16: endpoints, resolver, Denver Dev) y a las
#     redes Docker: si;
#   - al resto de 10/8, 172.16/12 y 192.168/16 (TGW): no.
#
# Contenedores (DOCKER-USER):
#   - relay-bd (172.30.11.20): solo 10.12.3.127:1433;
#   - filtro-ia (172.30.11.10): solo 443 a direcciones publicas y DNS (53) al
#     resolver de la VPC (10.12.0.2). El DNS embebido de Docker reenvia las
#     consultas desde la red del contenedor: sin esta regla, el corte a 10/8
#     deja al filtro sin resolver api.anthropic.com (ConnectTimeout);
#   - nadie: IMDS, link-local ni redes privadas;
#   - la red 'interna' (172.30.10.0/24) no tiene salida (internal: true).
#
# Lo corre filtro-ia-red.service despues de docker (que crea DOCKER-USER y no
# la vacia al reiniciar).
set -euo pipefail

DOCKER=172.30.0.0/16
FILTRO=172.30.11.10/32
RELAY=172.30.11.20/32
DENVER=10.12.3.127/32
RESOLVER=10.12.0.2/32   # resolver de la VPC: base del CIDR + 2
VPC=10.12.0.0/16

# --- host --------------------------------------------------------------------
iptables -N FILTRO-IA-SALIDA 2>/dev/null || true
iptables -F FILTRO-IA-SALIDA
s() { iptables -A FILTRO-IA-SALIDA "$@"; }
s -o lo -j RETURN
s -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
s -d "$VPC" -j RETURN
s -d "$DOCKER" -j RETURN
s -d 10.0.0.0/8 -j DROP
s -d 172.16.0.0/12 -j DROP
s -d 192.168.0.0/16 -j DROP
s -j RETURN
iptables -C OUTPUT -j FILTRO-IA-SALIDA 2>/dev/null || iptables -I OUTPUT 1 -j FILTRO-IA-SALIDA

# --- contenedores ------------------------------------------------------------
iptables -N DOCKER-USER 2>/dev/null || true
iptables -F DOCKER-USER
d() { iptables -A DOCKER-USER "$@"; }
d -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
d -s "$DOCKER" -d "$DOCKER" -j RETURN
d -s "$RELAY" -d "$DENVER" -p tcp --dport 1433 -j RETURN
d -s "$FILTRO" -d "$RESOLVER" -p udp --dport 53 -j RETURN
d -s "$FILTRO" -d "$RESOLVER" -p tcp --dport 53 -j RETURN
d -s "$DOCKER" -d 169.254.0.0/16 -j DROP
d -s "$DOCKER" -d 10.0.0.0/8 -j DROP
d -s "$DOCKER" -d 172.16.0.0/12 -j DROP
d -s "$DOCKER" -d 192.168.0.0/16 -j DROP
d -s "$FILTRO" -p tcp --dport 443 -j RETURN
d -s "$DOCKER" -j DROP
d -j RETURN

echo "reglas aplicadas:"
iptables -S FILTRO-IA-SALIDA
iptables -S DOCKER-USER
