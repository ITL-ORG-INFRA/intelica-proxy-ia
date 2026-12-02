# SG de la EC2: sin entrada (acceso solo por SSM Session Manager) y con salida
# minima. 443 a 0.0.0.0/0 porque SSM y ECR no tienen VPC endpoint en
# portal-dev y salen por el NAT; el corte hacia el TGW lo hace el host
# (docker/host/filtro-ia-red.sh).
#
# La unica entrada posible es la del filtro desde la VPN (var.acceso_vpn_sg_ids,
# vacia por defecto). La description del SG sigue diciendo "sin entrada":
# cambiarla obliga a reemplazar el SG.

resource "aws_security_group" "filtro" {
  name        = local.nombre.sg
  description = "filtro-ia: sin entrada; salida 443 (Anthropic, SSM, ECR) y 1433 a Denver Dev"
  vpc_id      = var.vpc_id

  tags = merge(local.tags, { Name = local.nombre.sg })

  lifecycle {
    precondition {
      condition     = data.aws_subnet.filtro.vpc_id == var.vpc_id
      error_message = "subnet_id no esta en vpc_id."
    }
  }
}

resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.filtro.id
  description       = "HTTPS por el NAT: api.anthropic.com, SSM, ECR; endpoints de la VPC"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"

  tags = merge(local.tags, { Name = "${local.nombre.sg}-salida-443" })
}

resource "aws_vpc_security_group_egress_rule" "denver" {
  security_group_id = aws_security_group.filtro.id
  description       = "SQL Server de Denver Dev (relay-bd)"
  ip_protocol       = "tcp"
  from_port         = 1433
  to_port           = 1433
  cidr_ipv4         = "${var.denver_ip}/32"

  tags = merge(local.tags, { Name = "${local.nombre.sg}-salida-1433" })
}

# Regla nueva en el SG de Denver Dev, que administra intelica-portal-infra con
# reglas sueltas (aws_security_group_rule, sin bloques inline): una regla
# suelta desde otro state no la pisa el siguiente apply de portal-infra.
resource "aws_vpc_security_group_ingress_rule" "denver_desde_filtro" {
  security_group_id            = data.aws_security_group.denver.id
  description                  = "filtro-ia (relay-bd de sfb-cat-ai) via 1433"
  ip_protocol                  = "tcp"
  from_port                    = 1433
  to_port                      = 1433
  referenced_security_group_id = aws_security_group.filtro.id

  tags = merge(local.tags, { Name = local.nombre.sg_denver })
}

# Entrada al filtro desde la VPN: laptop con Pritunl -> nodo de Pritunl (NAT)
# -> TGW -> 8080 de la EC2 -> DNAT de Docker -> filtro-ia (172.30.11.10). El
# filtro exige el token interno en x-api-key; GET /salud es lo unico sin token.
# En el host no hace falta abrir nada: DOCKER-USER (filtro-ia-red.sh) solo
# corta lo que sale de las redes Docker.
resource "aws_vpc_security_group_ingress_rule" "filtro_desde_vpn" {
  for_each = toset(var.acceso_vpn_sg_ids)

  security_group_id            = aws_security_group.filtro.id
  description                  = "filtro-ia por HTTP desde la VPN (Pritunl) via 8080"
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
  referenced_security_group_id = each.value

  tags = merge(local.tags, { Name = "${local.nombre.sg}-entrada-8080-${each.value}" })
}
