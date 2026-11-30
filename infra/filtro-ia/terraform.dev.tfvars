# portal-dev (891376942769), eu-south-2. Valores leidos con aws_api el 2026-11-29.

aws_region = "eu-south-2"
account_id = "891376942769"

global_tags = {
  coid    = "itl"
  assetid = "0003"
  apid    = "proxy-ia"
  env     = "dev"
}

# MAYUSCULAS (convenciones-intelica). El bloque proxy_ia de portal-infra usa
# "Cuotas": no se copia.
cost_center = "CUOTAS"

prefix_resource_name = "itl-0003-proxy-ia-dev"
stack_number         = "03"

vpc_id       = "vpc-0fbd191d169cc9efb"    # 10.12.0.0/16 (+ 10.23.0.0/16)
subnet_id    = "subnet-0c353ee340c3da15e" # privada, eu-south-2a, 10.12.3.0/24
denver_sg_id = "sg-0922640d2a80f5742"     # AMZ-DENVER-DEV (reglas sueltas en portal-infra, sin inline)
denver_ip    = "10.12.3.127"

instance_type     = "t3.small"
root_volume_gb    = 30
ami_ssm_parameter = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"

compose_version = "v5.8.1"
compose_sha256  = "cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359"

# Opcion A aprobada el 2026-11-30: 12 h de lunes a viernes, US$11,00/mes en total.
horario = {
  habilitado = true
  zona       = "America/Lima"
  encender   = "cron(0 8 ? * MON-FRI *)"
  apagar     = "cron(0 20 ? * MON-FRI *)"
}

sns_topic_name     = "itl-0003-proxy-ia-dev-sns-alarms-03"
log_retention_days = 90

# Mismo trust que itl-0003-proxy-ia-dev-role-ci-03: org 186738147, repo 1343321907.
github_oidc_sub = "repo:*@186738147/*@1343321907:environment:dev"
