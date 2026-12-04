locals {
  region = data.aws_region.actual.region
  cuenta = data.aws_caller_identity.actual.account_id

  # El provider de portal-infra pone sus default_tags (apid=portal). Cada
  # recurso de aca lleva los suyos (apid=proxy-ia, c_cost), que pisan a esos.
  tags = merge(var.global_tags, { c_cost = var.cost_center })

  pre   = var.prefix_resource_name
  stack = var.stack_number

  # nombre segun el catalogo: <pre>-<tipo>-<nombre>-<nn>
  nombre = {
    ec2                = "${local.pre}-ec2-filtro-ia-${local.stack}"
    ebs_raiz           = "${local.pre}-ebs-filtro-ia-raiz-${local.stack}"
    sg                 = "${local.pre}-sg-ec2-filtro-ia-${local.stack}"
    sg_denver          = "${local.pre}-sg-denver-filtro-ia-${local.stack}"
    rol_ec2            = "${local.pre}-role-ec2-filtro-ia-${local.stack}"
    rol_scheduler      = "${local.pre}-role-sch-filtro-ia-${local.stack}"
    rol_ci             = "${local.pre}-role-ci-filtro-ia-${local.stack}"
    secreto_anthropic  = "${local.pre}-secret-filtro-ia-anthropic-${local.stack}"
    secreto_sfb        = "${local.pre}-secret-filtro-ia-sfb-conexiones-${local.stack}"
    secreto_token      = "${local.pre}-secret-filtro-ia-token-${local.stack}"
    sch_encender       = "${local.pre}-sch-filtro-ia-start-${local.stack}"
    sch_apagar         = "${local.pre}-sch-filtro-ia-stop-${local.stack}"
    log_group          = "/aws/ec2/${local.pre}-ec2-filtro-ia-${local.stack}"
    metricas_namespace = "IntelicaProxyIA/FiltroIA"
  }

  # Una ECR por imagen (playbook-contenedores). sfb va con el apid de proxy-ia
  # mientras D9 no diga otra cosa.
  repos = {
    filtro = "${local.pre}-ecr-filtro-ia-${local.stack}"
    relay  = "${local.pre}-ecr-relay-bd-${local.stack}"
    sfb    = "${local.pre}-ecr-sfb-cat-ai-${local.stack}"
  }

  registro_ecr = "${local.cuenta}.dkr.ecr.${local.region}.amazonaws.com"
}
