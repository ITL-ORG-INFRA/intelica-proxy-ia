# Los secretos nacen vacios. El valor lo carga Diego por fuera de Terraform
# (README.md), igual que con proxy-ia: un valor en el state seria un secreto en
# S3 en texto claro.

resource "aws_secretsmanager_secret" "anthropic" {
  name                    = local.nombre.secreto_anthropic
  description             = "Llave de Anthropic del workspace propio de filtro-ia (D6). Solo la lee la EC2 del filtro."
  recovery_window_in_days = 7

  tags = merge(local.tags, { Name = local.nombre.secreto_anthropic })
}

resource "aws_secretsmanager_secret" "sfb_conexiones" {
  name                    = local.nombre.secreto_sfb
  description             = "JSON con FEE_INFERENCE_DB_CONNECTION_STRING y FEE_INFERENCE_LEGACY_CONNECTION_STRING de sfb-cat-ai (Server=relay-bd,1433)."
  recovery_window_in_days = 7

  tags = merge(local.tags, { Name = local.nombre.secreto_sfb })
}
