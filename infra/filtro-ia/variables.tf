variable "aws_region" {
  description = "Region de la cuenta."
  type        = string
}

variable "account_id" {
  description = "Cuenta donde se aplica. El provider se niega a tocar otra."
  type        = string
}

variable "global_tags" {
  description = "coid, assetid, apid y env. Van a default_tags."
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

# --- EC2 ---------------------------------------------------------------------

variable "instance_type" {
  type = string
}

variable "root_volume_gb" {
  description = "gp3. Imagenes de sfb (ODBC, pdfplumber) y del filtro, y /srv/sfb."
  type        = number
}

variable "ami_ssm_parameter" {
  description = "Parametro publico de SSM con la AMI de Amazon Linux 2023. Se lee al crear; despues la AMI no cambia sola (ignore_changes)."
  type        = string
}

variable "compose_version" {
  description = "Version del plugin docker compose (GitHub releases de docker/compose)."
  type        = string
}

variable "compose_sha256" {
  description = "sha256 de docker-compose-linux-x86_64 de esa version. Fijado aca: si el binario cambia, el arranque falla."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.compose_sha256))
    error_message = "compose_sha256 es un sha256 en hex (64 caracteres)."
  }
}

# --- horario (D7-b) ----------------------------------------------------------

variable "horario" {
  description = "Encendido y apagado por EventBridge Scheduler, en la zona indicada."
  type = object({
    habilitado = bool
    zona       = string
    encender   = string
    apagar     = string
  })
}

# --- observabilidad ----------------------------------------------------------

variable "sns_topic_name" {
  description = "Topic de alarmas de proxy-ia (lo crea intelica-portal-infra). Se reusa."
  type        = string
}

variable "log_retention_days" {
  type = number
}

# --- CI ----------------------------------------------------------------------

variable "github_oidc_sub" {
  description = "Condicion sub del rol del CI: IDs numericos de la org y del repo + environment (docs/FRONTERA-CON-TERRAFORM.md)."
  type        = string
}
