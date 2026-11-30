# Modulo del filtro sincrono filtro-ia. No tiene provider ni backend: lo
# instancia intelica-portal-infra (module "filtro_ia"), fijado a un tag de este
# repo, y los recursos quedan en su state. Ver README.md.

terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.27.0, < 7.0.0"
    }
  }
}
