# Horario (D7-b): de lunes a viernes, 08:00 a 20:00 de Lima (opcion A, aprobada el 2026-11-30). Fuera de horario
# se prende a mano por la consola o por SSM.
#
# EventBridge Scheduler no admite tags en un schedule: los 5 tags quedan en el
# rol y en la EC2.

resource "aws_scheduler_schedule" "encender" {
  count = var.horario.habilitado ? 1 : 0

  name                         = local.nombre.sch_encender
  description                  = "Prende la EC2 de filtro-ia"
  schedule_expression          = var.horario.encender
  schedule_expression_timezone = var.horario.zona

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:startInstances"
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ InstanceIds = [aws_instance.filtro.id] })
  }
}

resource "aws_scheduler_schedule" "apagar" {
  count = var.horario.habilitado ? 1 : 0

  name                         = local.nombre.sch_apagar
  description                  = "Apaga la EC2 de filtro-ia"
  schedule_expression          = var.horario.apagar
  schedule_expression_timezone = var.horario.zona

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:stopInstances"
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ InstanceIds = [aws_instance.filtro.id] })
  }
}
