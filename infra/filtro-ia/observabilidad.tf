# Log group del filtro (driver awslogs del compose) y alarmas al topic de
# proxy-ia. Cada clase tiene su alarma: CHD despierta a una persona, ESQUEMA
# solo pide actualizar la politica (mismo criterio que sanitize.SEVERITY).
#
# Los campos los escribe src/filtro/servidor.py en la linea "peticion":
#   bloq_chd, bloq_esquema, bloq_secreto  hallazgos que bloquean en la ida
#   pan_respuesta                         bloqueos en la respuesta (P10)
#   evento=hallazgo, clase=SAD_CONTEXTO   CVV/PIN en contexto registrados (D2)
#   evento=canary_resumen, canary_fallos  canary (P12)

resource "aws_cloudwatch_log_group" "filtro" {
  name              = local.nombre.log_group
  retention_in_days = var.log_retention_days

  tags = { Name = local.nombre.log_group }
}

locals {
  alarmas = {
    chd = {
      patron      = "{ $.evento = \"peticion\" && $.bloq_chd > 0 }"
      valor       = "$.bloq_chd"
      descripcion = "CRITICO: el filtro bloqueo datos de tarjeta (PAN, banda, campo sensible o binario) en una peticion de sfb. La fuente de sfb cambio o hay un falso positivo: revisar los eventos 'hallazgo' (sin valores) del log group."
    }
    pan-respuesta = {
      patron      = "{ $.evento = \"peticion\" && $.pan_respuesta > 0 }"
      valor       = "$.pan_respuesta"
      descripcion = "CRITICO: la respuesta del modelo traia un PAN o una banda y no se libero a sfb (P10)."
    }
    secreto = {
      patron      = "{ $.evento = \"peticion\" && $.bloq_secreto > 0 }"
      valor       = "$.bloq_secreto"
      descripcion = "CRITICO: una peticion de sfb llevaba una credencial (D-1). Se bloqueo; revisar de donde salio y rotarla si corresponde."
    }
    esquema = {
      patron      = "{ $.evento = \"peticion\" && $.bloq_esquema > 0 }"
      valor       = "$.bloq_esquema"
      descripcion = "AVISO: una peticion no encaja con la politica sincrona (campo, bloque o cabecera nuevos). Suele ser un cambio del SDK de sfb: actualizar src/filtro/politica_sincrona.py."
    }
    sad-contexto = {
      patron      = "{ $.evento = \"hallazgo\" && $.clase = \"SAD_CONTEXTO\" }"
      valor       = "1"
      descripcion = "AVISO: CVV o PIN en contexto, registrado sin bloquear (D2). Con el ensayo se decide si pasa a bloquear."
    }
    canary = {
      patron      = "{ $.evento = \"canary_resumen\" && $.canary_fallos > 0 }"
      valor       = "$.canary_fallos"
      descripcion = "CRITICO: el canary del filtro encontro un caso que no se comporto como dice acciones.py (por ejemplo, un PAN de prueba que no se bloqueo)."
    }
  }
}

resource "aws_cloudwatch_log_metric_filter" "filtro" {
  for_each = local.alarmas

  name           = "filtro-ia-${each.key}"
  log_group_name = aws_cloudwatch_log_group.filtro.name
  pattern        = each.value.patron

  metric_transformation {
    name          = each.key
    namespace     = local.nombre.metricas_namespace
    value         = each.value.valor
    default_value = null
    unit          = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "filtro" {
  for_each = local.alarmas

  alarm_name          = "${local.pre}-alarm-filtro-ia-${each.key}-${local.stack}"
  alarm_description   = each.value.descripcion
  namespace           = local.nombre.metricas_namespace
  metric_name         = aws_cloudwatch_log_metric_filter.filtro[each.key].metric_transformation[0].name
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  # La EC2 se apaga de noche y el fin de semana: sin datos no es una falla.
  treat_missing_data = "notBreaching"
  alarm_actions      = [data.aws_sns_topic.alarmas_proxy_ia.arn]
  ok_actions         = [data.aws_sns_topic.alarmas_proxy_ia.arn]

  tags = { Name = "${local.pre}-alarm-filtro-ia-${each.key}-${local.stack}" }
}
