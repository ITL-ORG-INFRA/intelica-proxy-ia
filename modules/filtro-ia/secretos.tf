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

# Token interno del filtro (x-api-key de sfb, del canary y de quien llama desde
# la VPN). Aparte de los otros dos a proposito: a quien se le da el token no se
# le da la llave real de Anthropic ni las credenciales de Denver. Vacio, la EC2
# genera uno al azar en cada arranque (el comportamiento anterior).
resource "aws_secretsmanager_secret" "token" {
  name                    = local.nombre.secreto_token
  description             = "Token interno de filtro-ia (64 hex): el x-api-key que el filtro acepta. Vacio: uno al azar en cada arranque de la EC2."
  recovery_window_in_days = 7

  tags = merge(local.tags, { Name = local.nombre.secreto_token })
}
