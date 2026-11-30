# tflint de Intelica. Este modulo no tiene default_tags: los tags van en cada recurso.
# Primera vez: tflint --init

config {
  call_module_type = "local"
}

plugin "terraform" {
  enabled = true
  preset  = "recommended"
}

plugin "aws" {
  enabled = true
  version = "0.38.0"
  source  = "github.com/terraform-linters/tflint-ruleset-aws"
}

# Tags obligatorios de Intelica (ver convenciones-intelica). La regla tiene en cuenta los
# default_tags del provider, así que alcanza con que estén en var.global_tags.
# Si c_cost va por módulo y no en default_tags, el aviso marca los recursos que no lo tienen.
rule "aws_resource_missing_tags" {
  enabled = true
  tags    = ["coid", "assetid", "apid", "env", "c_cost"]
}

rule "terraform_naming_convention" {
  enabled = true
  format  = "snake_case"
}

rule "terraform_required_version" {
  enabled = true
}

rule "terraform_required_providers" {
  enabled = true
}
