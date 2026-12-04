# Plan del modulo con un provider simulado: no toca AWS.
#   terraform init -backend=false && terraform test -var-file=tests/dev.tfvars

mock_provider "aws" {
  mock_data "aws_region" {
    defaults = { region = "eu-south-2" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "891376942769" }
  }
  mock_data "aws_subnet" {
    defaults = { vpc_id = "vpc-0fbd191d169cc9efb" }
  }
  mock_data "aws_ssm_parameter" {
    defaults = { insecure_value = "ami-0123456789abcdef0" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::891376942769:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

run "plan_dev" {
  command = plan

  assert {
    condition     = aws_instance.filtro.instance_type == "t3.small"
    error_message = "El costo aprobado es con t3.small."
  }

  assert {
    condition = (
      aws_instance.filtro.metadata_options[0].http_tokens == "required" &&
      aws_instance.filtro.metadata_options[0].http_put_response_hop_limit == 1
    )
    error_message = "IMDSv2 con hop 1: ningun contenedor llega a las credenciales del rol."
  }

  assert {
    condition     = aws_instance.filtro.associate_public_ip_address == false
    error_message = "La EC2 no lleva IP publica."
  }

  assert {
    condition     = length(aws_instance.filtro.user_data_base64) < 16384
    error_message = "user_data pasa el limite de 16 KB de EC2."
  }

  assert {
    condition = alltrue([
      aws_instance.filtro.tags["apid"] == "proxy-ia",
      aws_instance.filtro.tags["c_cost"] == "CUOTAS",
      aws_instance.filtro.tags["Name"] == "itl-0003-proxy-ia-dev-ec2-filtro-ia-03",
      aws_secretsmanager_secret.anthropic.tags["apid"] == "proxy-ia",
      aws_vpc_security_group_ingress_rule.denver_desde_filtro.tags["c_cost"] == "CUOTAS",
    ])
    error_message = "Los recursos llevan apid=proxy-ia y c_cost=CUOTAS, que pisan los default_tags de portal-infra."
  }

  assert {
    condition = (
      aws_scheduler_schedule.encender[0].schedule_expression == "cron(0 8 ? * MON-FRI *)" &&
      aws_scheduler_schedule.apagar[0].schedule_expression == "cron(0 20 ? * MON-FRI *)" &&
      aws_scheduler_schedule.encender[0].schedule_expression_timezone == "America/Lima"
    )
    error_message = "El horario aprobado es de lunes a viernes de 08:00 a 20:00 de Lima."
  }

  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.denver_desde_filtro.security_group_id == "sg-0922640d2a80f5742" &&
      aws_vpc_security_group_ingress_rule.denver_desde_filtro.from_port == 1433
    )
    error_message = "La unica regla sobre algo existente es 1433 en el SG de Denver Dev."
  }

  assert {
    condition = (
      aws_secretsmanager_secret.token.name == "itl-0003-proxy-ia-dev-secret-filtro-ia-token-03" &&
      aws_secretsmanager_secret.token.tags["c_cost"] == "CUOTAS" &&
      output.secretos.token == aws_secretsmanager_secret.token.name
    )
    error_message = "El token interno va en su propio secreto, aparte de la llave de Anthropic y de las conexiones de sfb."
  }

  assert {
    condition     = alltrue([for r in aws_ecr_repository.imagen : r.image_tag_mutability == "IMMUTABLE"])
    error_message = "Las ECR son inmutables."
  }

  assert {
    condition     = alltrue([for a in aws_cloudwatch_metric_alarm.filtro : contains(a.alarm_actions, var.sns_topic_arn)])
    error_message = "Todas las alarmas van al topic de proxy-ia."
  }
}

run "sin_acceso_vpn_por_defecto" {
  command = plan

  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.filtro_desde_vpn) == 0 && output.url_vpn == null
    error_message = "Sin acceso_vpn_sg_ids, el SG del filtro no tiene entrada (qa y prd)."
  }
}

run "acceso_vpn_desde_pritunl" {
  command = plan

  variables {
    acceso_vpn_sg_ids = ["sg-0aa6d55bd394447f6"]
  }

  assert {
    condition = (
      length(aws_vpc_security_group_ingress_rule.filtro_desde_vpn) == 1 &&
      aws_vpc_security_group_ingress_rule.filtro_desde_vpn["sg-0aa6d55bd394447f6"].from_port == 8080 &&
      aws_vpc_security_group_ingress_rule.filtro_desde_vpn["sg-0aa6d55bd394447f6"].to_port == 8080 &&
      aws_vpc_security_group_ingress_rule.filtro_desde_vpn["sg-0aa6d55bd394447f6"].referenced_security_group_id == "sg-0aa6d55bd394447f6"
    )
    error_message = "Con la VPN, una sola regla: 8080 desde el SG de los nodos de Pritunl."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.filtro_desde_vpn["sg-0aa6d55bd394447f6"].tags["c_cost"] == "CUOTAS"
    error_message = "La regla lleva los tags de proxy-ia."
  }
}

run "acceso_vpn_rechaza_cidr" {
  command = plan

  variables {
    acceso_vpn_sg_ids = ["10.18.0.0/16"]
  }

  expect_failures = [var.acceso_vpn_sg_ids]
}
