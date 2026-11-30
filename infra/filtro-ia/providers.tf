# Infra del filtro sincrono filtro-ia (portal-dev, eu-south-2).
#
# Vive en intelica-proxy-ia por decision de Diego (2026-11-29), como excepcion
# al reparto de docs/FRONTERA-CON-TERRAFORM.md: el resto de proxy-ia sigue en
# intelica-portal-infra. Lo aplica Diego (ver README.md de esta carpeta).

terraform {
  required_version = ">= 1.11" # use_lockfile en el backend S3

  # bucket, key y region salen de backend-<entorno>.hcl
  backend "s3" {}

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.27.0" # la misma que intelica-portal-infra
    }
    cloudinit = {
      source  = "hashicorp/cloudinit"
      version = "= 2.4.1"
    }
  }
}

provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = merge(var.global_tags, { c_cost = var.cost_center })
  }
}
