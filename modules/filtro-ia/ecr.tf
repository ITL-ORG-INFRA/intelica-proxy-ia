# Tags inmutables, escaneo al subir y la lifecycle del playbook de contenedores
# (pin-* nunca expira; sin tag, 7 dias; con tag, las 30 mas nuevas).

resource "aws_ecr_repository" "imagen" {
  for_each = local.repos

  name                 = each.value
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }

  tags = merge(local.tags, { Name = each.value })
}

resource "aws_ecr_lifecycle_policy" "imagen" {
  for_each = aws_ecr_repository.imagen

  repository = each.value.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Imagenes fijadas con un tag pin-*: no expiran nunca."
        selection    = { tagStatus = "tagged", tagPatternList = ["pin-*"], countType = "imageCountMoreThan", countNumber = 9999 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 10
        description  = "Sin tag: se borran a los 7 dias del push."
        selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 7 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 20
        description  = "Con tag: se conservan las 30 mas nuevas (rollback de varias versiones atras)."
        selection    = { tagStatus = "tagged", tagPatternList = ["*"], countType = "imageCountMoreThan", countNumber = 30 }
        action       = { type = "expire" }
      },
    ]
  })
}
