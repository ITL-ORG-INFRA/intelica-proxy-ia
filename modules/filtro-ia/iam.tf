# --- rol de la EC2 -----------------------------------------------------------
# SSM (acceso sin SSH), leer sus 3 secretos, bajar sus 3 imagenes y escribir en
# su log group. Nada mas: no ve la llave del proxy por lotes ni ningun bucket.

data "aws_iam_policy_document" "confianza_ec2" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ec2" {
  name               = local.nombre.rol_ec2
  description        = "EC2 de filtro-ia: SSM, sus secretos, sus imagenes y su log group"
  assume_role_policy = data.aws_iam_policy_document.confianza_ec2.json

  tags = merge(local.tags, { Name = local.nombre.rol_ec2 })
}

resource "aws_iam_role_policy_attachment" "ec2_ssm" {
  role       = aws_iam_role.ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "ec2" {
  statement {
    sid       = "LeerSusSecretos"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.anthropic.arn, aws_secretsmanager_secret.sfb_conexiones.arn, aws_secretsmanager_secret.token.arn]
  }

  statement {
    sid       = "LoginEcr"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"] # la accion no admite recurso
  }

  statement {
    sid       = "BajarSusImagenes"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    resources = [for r in aws_ecr_repository.imagen : r.arn]
  }

  statement {
    sid       = "EscribirSuLogGroup"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = ["${aws_cloudwatch_log_group.filtro.arn}:*"]
  }
}

resource "aws_iam_role_policy" "ec2" {
  name   = "filtro-ia"
  role   = aws_iam_role.ec2.id
  policy = data.aws_iam_policy_document.ec2.json
}

resource "aws_iam_instance_profile" "ec2" {
  name = local.nombre.rol_ec2
  role = aws_iam_role.ec2.name

  tags = merge(local.tags, { Name = local.nombre.rol_ec2 })
}

# --- rol de EventBridge Scheduler (D7-b) -------------------------------------

data "aws_iam_policy_document" "confianza_scheduler" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.cuenta]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = local.nombre.rol_scheduler
  description        = "Prende y apaga la EC2 de filtro-ia segun el horario"
  assume_role_policy = data.aws_iam_policy_document.confianza_scheduler.json

  tags = merge(local.tags, { Name = local.nombre.rol_scheduler })
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["ec2:StartInstances", "ec2:StopInstances"]
    resources = [aws_instance.filtro.arn]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "encender-apagar"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

# --- rol del CI de este repo (OIDC) ------------------------------------------
# Solo sube imagenes a sus 3 ECR. No despliega: el despliegue lo hace Diego por
# SSM (filtro-ia-desplegar). Mismo trust que itl-0003-proxy-ia-dev-role-ci-03.

data "aws_iam_policy_document" "confianza_ci" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [var.github_oidc_sub]
    }
  }
}

resource "aws_iam_role" "ci" {
  name                 = local.nombre.rol_ci
  description          = "CI de intelica-proxy-ia: sube las imagenes de filtro-ia a ECR (environment dev)"
  assume_role_policy   = data.aws_iam_policy_document.confianza_ci.json
  max_session_duration = 3600

  tags = merge(local.tags, { Name = local.nombre.rol_ci })
}

data "aws_iam_policy_document" "ci" {
  statement {
    sid       = "LoginEcr"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "SubirImagenes"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
      "ecr:BatchGetImage",
      "ecr:DescribeImages",
      "ecr:DescribeImageScanFindings",
    ]
    resources = [for r in aws_ecr_repository.imagen : r.arn]
  }
}

resource "aws_iam_role_policy" "ci" {
  name   = "subir-imagenes"
  role   = aws_iam_role.ci.id
  policy = data.aws_iam_policy_document.ci.json
}
