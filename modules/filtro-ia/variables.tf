variable "global_tags" {
  description = "coid, assetid, apid y env de filtro-ia (apid = proxy-ia). Van en cada recurso y pisan los default_tags de quien llama."
  type        = map(string)

  validation {
    condition     = alltrue([for k in ["coid", "assetid", "apid", "env"] : contains(keys(var.global_tags), k)])
    error_message = "global_tags necesita coid, assetid, apid y env."
  }
}

variable "cost_center" {
  description = "Valor del tag c_cost, en MAYUSCULAS (convenciones-intelica)."
  type        = string

  validation {
    condition     = var.cost_center == upper(var.cost_center)
    error_message = "c_cost va en MAYUSCULAS: Cost Explorer distingue Cuotas de CUOTAS."
  }
}

variable "prefix_resource_name" {
  description = "itl-<assetid>-<apid>-<env>."
  type        = string
}

variable "stack_number" {
  description = "nn de los nombres."
  type        = string
}

# --- red ---------------------------------------------------------------------

variable "vpc_id" {
  type = string
}

variable "subnet_id" {
  description = "Subred privada donde va la EC2 (sin IP publica, sale por el NAT)."
  type        = string
}

variable "denver_sg_id" {
  description = "SG de AMZ-DENVER-DEV. Se le agrega una regla de entrada 1433 desde el SG del filtro."
  type        = string
}

variable "denver_ip" {
  description = "IP privada de Denver Dev. Debe coincidir con DENVER_HOST del compose y con filtro-ia-red.sh."
  type        = string
}

variable "acceso_vpn_sg_ids" {
  description = <<-EOT
    SG de origen que pueden llamar al filtro por HTTP en el 8080 de la EC2: los
    nodos de Pritunl (intelica-network), que hacen NAT de los clientes de la VPN
    y llegan por el TGW. Es el mismo origen que ya tiene el SG de Denver Dev.
    Vacio = sin entrada (qa, prd). HTTP sin cifrar entre Pritunl y la EC2: solo
    para probar sfb desde una laptop en dev, nunca con datos reales.
  EOT
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for id in var.acceso_vpn_sg_ids : can(regex("^sg-[0-9a-f]{8,17}$", id))])
    error_message = "acceso_vpn_sg_ids lleva IDs de security group (sg-...)."
  }
}

# --- EC2 ---------------------------------------------------------------------

variable "instance_type" {
  description = "t3.small: el costo aprobado el 2026-11-30 (opcion A) se calculo con este tipo."
  type        = string
  default     = "t3.small"
}

variable "root_volume_gb" {
  description = "gp3. Imagenes de sfb (ODBC, pdfplumber) y del filtro, y /srv/sfb."
  type        = number
  default     = 30
}

variable "ami_ssm_parameter" {
  description = "Parametro publico de SSM con la AMI de Amazon Linux 2023. Se lee al crear; despues la AMI no cambia sola (ignore_changes)."
  type        = string
  default     = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

variable "compose_version" {
  description = "Version del plugin docker compose (GitHub releases de docker/compose)."
  type        = string
  default     = "v5.8.1"
}

variable "compose_sha256" {
  description = "sha256 de docker-compose-linux-x86_64 de esa version. Fijado aca: si el binario cambia, el arranque falla."
  type        = string
  default     = "cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359"

  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.compose_sha256))
    error_message = "compose_sha256 es un sha256 en hex (64 caracteres)."
  }
}

# --- horario (D7-b) ----------------------------------------------------------

variable "horario" {
  description = "Encendido y apagado por EventBridge Scheduler, en la zona indicada. Default: opcion A aprobada el 2026-11-30 (12 h de lunes a viernes)."
  type = object({
    habilitado = bool
    zona       = string
    encender   = string
    apagar     = string
  })
  default = {
    habilitado = true
    zona       = "America/Lima"
    encender   = "cron(0 8 ? * MON-FRI *)"
    apagar     = "cron(0 20 ? * MON-FRI *)"
  }
}

# --- observabilidad ----------------------------------------------------------

variable "sns_topic_arn" {
  description = "Topic de alarmas de proxy-ia. En portal-infra: module.proxy_ia[0].alarms_topic_arn."
  type        = string
}

variable "log_retention_days" {
  type    = number
  default = 90
}

# --- CI ----------------------------------------------------------------------

variable "github_oidc_sub" {
  description = "Condicion sub del rol del CI: IDs numericos de la org y del repo + environment (docs/FRONTERA-CON-TERRAFORM.md)."
  type        = string
}
