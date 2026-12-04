# EC2 del filtro. Sin IP publica, sin key pair, sin SSH: se entra por SSM.
# IMDSv2 con hop limit 1: ningun contenedor llega a las credenciales del rol
# (las credenciales las lee el host al arrancar, filtro-ia-secretos.sh).

locals {
  host = "${path.module}/../../docker/host"

  instancia_env = <<-ENV
    AWS_REGION=${local.region}
    ECR=${local.registro_ecr}
    REPO_FILTRO=${local.repos.filtro}
    REPO_RELAY=${local.repos.relay}
    REPO_SFB=${local.repos.sfb}
    LOG_GROUP=${local.nombre.log_group}
    SECRETO_ANTHROPIC=${local.nombre.secreto_anthropic}
    SECRETO_SFB=${local.nombre.secreto_sfb}
    SECRETO_TOKEN=${local.nombre.secreto_token}
  ENV

  archivos = [
    { path = "/etc/filtro-ia/instancia.env", permissions = "0644", content = local.instancia_env },
    { path = "/etc/docker/daemon.json", permissions = "0644", content = jsonencode({
      # sin docker0: solo existen las redes del compose (172.30.10/24 y 172.30.11/24)
      bridge              = "none"
      "no-new-privileges" = true
      "userland-proxy"    = false
      "log-driver"        = "local"
    }) },
    { path = "/usr/local/sbin/filtro-ia-secretos", permissions = "0750", content = file("${local.host}/filtro-ia-secretos.sh") },
    { path = "/usr/local/sbin/filtro-ia-red", permissions = "0750", content = file("${local.host}/filtro-ia-red.sh") },
    { path = "/usr/local/sbin/filtro-ia-desplegar", permissions = "0750", content = file("${local.host}/filtro-ia-desplegar.sh") },
    { path = "/usr/local/bin/sfb", permissions = "0755", content = file("${local.host}/sfb") },
    { path = "/etc/systemd/system/filtro-ia-secretos.service", permissions = "0644", content = file("${local.host}/systemd/filtro-ia-secretos.service") },
    { path = "/etc/systemd/system/filtro-ia-red.service", permissions = "0644", content = file("${local.host}/systemd/filtro-ia-red.service") },
    { path = "/etc/systemd/system/filtro-ia.service", permissions = "0644", content = file("${local.host}/systemd/filtro-ia.service") },
    { path = "/etc/systemd/system/filtro-ia-canary.service", permissions = "0644", content = file("${local.host}/systemd/filtro-ia-canary.service") },
    { path = "/etc/systemd/system/filtro-ia-canary.timer", permissions = "0644", content = file("${local.host}/systemd/filtro-ia-canary.timer") },
  ]

  plugin_compose = "/usr/local/lib/docker/cli-plugins/docker-compose"
  url_compose    = "https://github.com/docker/compose/releases/download/${var.compose_version}/docker-compose-linux-x86_64"
}

# cloud-config gzip en base64: cloud-init lo descomprime solo. Sin el provider
# cloudinit, quien instancia el modulo no tiene que sumar otro provider.
locals {
  cloud_config = "#cloud-config\n${yamlencode({
    write_files = [for a in local.archivos : merge(a, { owner = "root:root" })]
    runcmd = [
      ["dnf", "install", "-y", "docker"],
      ["install", "-d", "-m", "0755", "/usr/local/lib/docker/cli-plugins"],
      ["curl", "-fsSL", "--retry", "5", "-o", local.plugin_compose, local.url_compose],
      ["sh", "-c", "echo '${var.compose_sha256}  ${local.plugin_compose}' | sha256sum -c -"],
      ["chmod", "0755", local.plugin_compose],
      ["install", "-d", "-m", "0750", "/etc/filtro-ia"],
      ["install", "-d", "-o", "10002", "-g", "10000", "/srv/sfb", "/srv/sfb/datos", "/srv/sfb/datos/snippets",
      "/srv/sfb/datos/guias", "/srv/sfb/datos/logs", "/srv/sfb/scratch"],
      ["systemctl", "daemon-reload"],
      ["systemctl", "enable", "docker.service", "filtro-ia-secretos.service", "filtro-ia-red.service",
      "filtro-ia.service", "filtro-ia-canary.timer"],
      ["systemctl", "start", "filtro-ia-secretos.service"],
      ["systemctl", "start", "docker.service"],
      ["systemctl", "start", "filtro-ia-red.service", "filtro-ia-canary.timer"],
    ]
  })}"
}

resource "aws_instance" "filtro" {
  ami                         = data.aws_ssm_parameter.ami_al2023.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [aws_security_group.filtro.id]
  iam_instance_profile        = aws_iam_instance_profile.ec2.name
  associate_public_ip_address = false
  monitoring                  = false
  user_data_base64            = base64gzip(local.cloud_config)

  # cloud-init solo corre en el primer arranque: si cambian los scripts del
  # host, la EC2 se reemplaza (el plan lo muestra como replace y el guard del
  # pipeline lo frena hasta revisarlo). Es stateless salvo /srv/sfb (guias y
  # snippets copiados a mano), que hay que volver a copiar.
  user_data_replace_on_change = true

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }

  # standard: sin cargos por creditos si extract pasa del 20 % de base del t3
  credit_specification {
    cpu_credits = "standard"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gb
    encrypted             = true
    delete_on_termination = true
    tags                  = merge(local.tags, { Name = local.nombre.ebs_raiz })
  }

  tags = merge(local.tags, {
    Name     = local.nombre.ec2
    schedule = "filtro-ia"
  })

  lifecycle {
    # La AMI se fija al crear. Una AMI nueva de AL2023 no reemplaza la EC2 sola.
    ignore_changes = [ami]
  }
}
