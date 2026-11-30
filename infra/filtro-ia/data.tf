data "aws_ssm_parameter" "ami_al2023" {
  name = var.ami_ssm_parameter
}

data "aws_sns_topic" "alarmas_proxy_ia" {
  name = var.sns_topic_name
}

data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

data "aws_security_group" "denver" {
  id = var.denver_sg_id
}

data "aws_subnet" "filtro" {
  id = var.subnet_id
}
