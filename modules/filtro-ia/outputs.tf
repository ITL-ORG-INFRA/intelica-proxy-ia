output "instancia_id" {
  description = "Para SSM: aws ssm start-session --target <id> --region eu-south-2"
  value       = aws_instance.filtro.id
}

output "repos_ecr" {
  description = "URL de cada ECR."
  value       = { for k, r in aws_ecr_repository.imagen : k => r.repository_url }
}

output "secretos" {
  description = "Nombres de los secretos (nacen vacios: cargar el valor por fuera de Terraform)."
  value = {
    anthropic      = aws_secretsmanager_secret.anthropic.name
    sfb_conexiones = aws_secretsmanager_secret.sfb_conexiones.name
    token          = aws_secretsmanager_secret.token.name
  }
}

output "log_group" {
  value = aws_cloudwatch_log_group.filtro.name
}

output "rol_ci_arn" {
  description = "Variable AWS_ROLE_FILTRO del environment dev en GitHub (.github/workflows/filtro.yml)."
  value       = aws_iam_role.ci.arn
}

output "sg_filtro" {
  value = aws_security_group.filtro.id
}

output "url_vpn" {
  description = "URL del filtro desde la VPN (ANTHROPIC_BASE_URL de sfb en una laptop). null sin acceso_vpn_sg_ids. Cambia si la EC2 se reemplaza."
  value       = length(var.acceso_vpn_sg_ids) > 0 ? "http://${aws_instance.filtro.private_ip}:8080" : null
}
