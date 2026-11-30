# Los valores que pasa intelica-portal-infra en dev (terraform.dev.tfvars,
# bloque filtro_ia). Los usan terraform test y tflint; no se aplican desde aca.

global_tags = {
  coid    = "itl"
  assetid = "0003"
  apid    = "proxy-ia"
  env     = "dev"
}
cost_center = "CUOTAS"

prefix_resource_name = "itl-0003-proxy-ia-dev"
stack_number         = "03"

vpc_id       = "vpc-0fbd191d169cc9efb"
subnet_id    = "subnet-0c353ee340c3da15e"
denver_sg_id = "sg-0922640d2a80f5742"
denver_ip    = "10.12.3.127"

sns_topic_arn   = "arn:aws:sns:eu-south-2:891376942769:itl-0003-proxy-ia-dev-sns-alarms-03"
github_oidc_sub = "repo:*@186738147/*@1343321907:environment:dev"
