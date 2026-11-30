# infra/filtro-ia — recursos del filtro síncrono (portal-dev)

Terraform de la EC2 donde corren `filtro-ia`, `relay-bd` y `sfb-cat-ai` en Docker Compose. Qué es el filtro y por qué: [`docs/FILTRO-SINCRONO.md`](../../docs/FILTRO-SINCRONO.md). Plan aprobado: `salidas/2026-11-28/plan-filtro-ia-sincrono.md`.

**Excepción a la frontera.** El resto de proxy-ia vive en `intelica-portal-infra`. Esta carpeta es la infra del filtro, en este repo por decisión de Diego (2026-11-29). Ver [`docs/FRONTERA-CON-TERRAFORM.md`](../../docs/FRONTERA-CON-TERRAFORM.md).

## Qué crea (todo en portal-dev, eu-south-2)

| Recurso | Nombre |
|---|---|
| EC2 t3.small, AL2023, sin IP pública, IMDSv2 hop 1, créditos `standard`, gp3 30 GB cifrado | `itl-0003-proxy-ia-dev-ec2-filtro-ia-03` |
| SG sin entrada; salida 443 y 1433 a Denver Dev | `itl-0003-proxy-ia-dev-sg-ec2-filtro-ia-03` |
| **Regla nueva en el SG de Denver Dev** `sg-0922640d2a80f5742`: 1433 desde el SG del filtro | `itl-0003-proxy-ia-dev-sg-denver-filtro-ia-03` |
| Rol + instance profile: SSM, sus 2 secretos, sus 3 ECR, su log group | `itl-0003-proxy-ia-dev-role-ec2-filtro-ia-03` |
| 2 secretos vacíos | `…-secret-filtro-ia-anthropic-03`, `…-secret-filtro-ia-sfb-conexiones-03` |
| 3 ECR inmutables con escaneo y lifecycle | `…-ecr-filtro-ia-03`, `…-ecr-relay-bd-03`, `…-ecr-sfb-cat-ai-03` |
| Log group (90 días) + 6 metric filters + 6 alarmas al topic de proxy-ia | `/aws/ec2/itl-0003-proxy-ia-dev-ec2-filtro-ia-03` |
| 2 schedules (L–V 08:00 y 20:00, Lima) + su rol | `…-sch-filtro-ia-start-03`, `…-sch-filtro-ia-stop-03`, `…-role-sch-filtro-ia-03` |
| Rol OIDC del CI (solo push a las 3 ECR, environment `dev`) | `…-role-ci-filtro-ia-03` |

Tags: `coid=itl assetid=0003 apid=proxy-ia env=dev c_cost=CUOTAS` (en `default_tags`), más `Name`. Lo único que toca algo existente es la regla del SG de Denver: un recurso nuevo, sin reemplazo.

El SG de Denver lo gestiona `intelica-portal-infra` (`aws_security_group.database_sg_denver`, sin bloques `ingress` en línea: cada regla es un recurso aparte). Por eso la regla de acá convive con las de allá. Si algún día ese SG pasa a tener reglas en línea, el apply de portal-infra borraría esta.

## Costo (aprobado el 2026-11-30, opción A)

US$11,00/mes en total (US$132/año), precio de lista de eu-south-2:

| | US$/mes |
|---|---|
| EC2 t3.small, L–V de 08:00 a 20:00 (261 h) | 5,95 |
| gp3 30 GB (se cobra también apagada) | 2,64 |
| 2 secretos | 0,80 |
| 6 alarmas | 0,60 |
| Logs (~1 GB/mes), ECR (~3 GB), NAT (~3 GB) | 1,01 |

Centro de costos `CUOTAS`. A los 30 días del despliegue se compara con lo facturado.

## Desplegar (lo hace Diego)

Claude no corre `terraform plan` ni `apply` contra AWS. Desde esta carpeta, con credenciales de portal-dev:

```bash
terraform init -backend-config=backend-dev.hcl
```

```bash
terraform plan -var-file=terraform.dev.tfvars -out=tfplan
```

Qué tiene que decir el plan: **Crear: 36 · Modificar: 0 · Reemplazar: 0 · Destruir: 0.** Ningún recurso existente cambia; la regla de Denver aparece como `aws_vpc_security_group_ingress_rule.denver_desde_filtro` (crear). Antes de aplicar, conviene pasar el validador de nombres del playbook:

```bash
terraform show -json tfplan > tfplan.json && python3 ~/.claude/skills/playbook-terraform/templates/validar-nombres.py tfplan.json
```

```bash
terraform apply tfplan
```

### Después del apply

1. **Cargar la llave de Anthropic** (D6: una llave nueva de un workspace propio `filtro-ia-dev`, con tope de gasto). En la consola de Secrets Manager → `itl-0003-proxy-ia-dev-secret-filtro-ia-anthropic-03` → *Retrieve secret value* → *Set secret value* → texto plano con la llave.
2. **Cargar las conexiones de sfb** en `itl-0003-proxy-ia-dev-secret-filtro-ia-sfb-conexiones-03`, como JSON. El servidor es `relay-bd`, no la IP de Denver:
   ```json
   {
     "FEE_INFERENCE_DB_CONNECTION_STRING": "Driver={ODBC Driver 18 for SQL Server};Server=relay-bd,1433;Database=<base de sfb>;Uid=<login>;Pwd=<clave>;Encrypt=yes;TrustServerCertificate=yes",
     "FEE_INFERENCE_LEGACY_CONNECTION_STRING": "Driver={ODBC Driver 18 for SQL Server};Server=relay-bd,1433;Database=ASSOCINV;Uid=<login de solo lectura>;Pwd=<clave>;Encrypt=yes;TrustServerCertificate=yes"
   }
   ```
   `TrustServerCertificate=yes` porque el nombre `relay-bd` no coincide con el certificado de Denver; el TLS sigue siendo de punta a punta (el relay no lo abre). En Linux no hay `Trusted_Connection`: hace falta un login SQL. Si la base propia de sfb todavía no existe, poner igual las dos claves: el filtro arranca sin ellas, sfb no.
3. **Reiniciar la EC2** (o, por SSM, `sudo systemctl restart filtro-ia-secretos docker`) para que lea los secretos.
4. **Variable del CI**: GitHub → Settings → Environments → `dev` → Variables → `AWS_ROLE_FILTRO` = output `rol_ci_arn`.

### Imágenes

- **filtro-ia y relay-bd**: las construye y sube `.github/workflows/filtro.yml` al mergear a main, con tag = commit corto. También se pueden construir en local:
  ```bash
  docker build -f docker/filtro-ia/Dockerfile --target runtime -t filtro-ia .
  ```
- **sfb-cat-ai** (D8 abierta): desde un checkout limpio de sfb:
  ```bash
  docker/sfb-cat-ai/construir.sh /ruta/a/sfb-cat-ai 891376942769.dkr.ecr.eu-south-2.amazonaws.com/itl-0003-proxy-ia-dev-ecr-sfb-cat-ai-03
  ```
  y después `docker push` de ese tag con credenciales de portal-dev.

### Desplegar los contenedores en la EC2

Por SSM Session Manager (consola de EC2 → Connect → Session Manager), o con Run Command (`AWS-RunShellScript`):

```bash
sudo filtro-ia-desplegar --filtro <tag> --relay <tag> --sfb <tag>
```

El primer despliegue queda en **modo ensayo**: el filtro escanea y registra, solo atiende `count_tokens` y `/v1/messages` responde 503. Con el filtro en ensayo se corre el ensayo T6:

```bash
sudo sfb infer --dry-run --count-tokens <argumentos de la familia>
```

Con el conteo por regla de los eventos `hallazgo` del log group (0 en las reglas que bloquean), se pasa a aplicar:

```bash
sudo filtro-ia-desplegar --modo aplicar
```

Otros: `sudo filtro-ia-desplegar --estado`, `sudo filtro-ia-desplegar --volver` (tags anteriores).

Las guías y snippets de sfb van en `/srv/sfb/datos/{guias,snippets}` (son confidenciales: no van a la imagen ni a S3 público). Ojo: si cambian los scripts del host, Terraform **reemplaza** la EC2 (`user_data_replace_on_change`) y `/srv/sfb` se pierde.

## Verificar (T7 y T11, lo que sigue al apply)

- EC2 con IMDSv2 hop 1, `standard`, sin IP pública, en `subnet-0c353ee340c3da15e` y con los 5 tags; las 2 schedules; la regla de Denver; secretos, ECR y alarmas con sus tags (`aws_api`, `resourcegroupstaggingapi GetResources`).
- `terraform plan` después del apply: sin cambios.
- Aislamiento (por SSM, en la EC2):
  ```bash
  sudo docker compose -f /etc/filtro-ia/compose.yaml --env-file /etc/filtro-ia/filtro-ia.env --profile sfb run --rm --entrypoint python sfb-cat-ai -c "import socket
  for h,p in [('api.anthropic.com',443),('1.1.1.1',443),('10.13.3.231',1433),('169.254.169.254',80),('filtro-ia',8080),('relay-bd',1433)]:
      s=socket.socket(); s.settimeout(3)
      try: s.connect((h,p)); print(h,p,'ABIERTO')
      except Exception as e: print(h,p,'cerrado',type(e).__name__)"
  ```
  Esperado: solo `filtro-ia:8080` y `relay-bd:1433` abiertos.

## Rollback

- Contenedores: `sudo filtro-ia-desplegar --volver`, o `--filtro <tag anterior>` (las ECR guardan las 30 últimas).
- Toda la infra: `terraform destroy -var-file=terraform.dev.tfvars` desde esta carpeta. Borra la EC2, el SG, los roles, los secretos (7 días de recuperación), las ECR y la regla de Denver. No hay datos que perder salvo `/srv/sfb`. Las ECR con imágenes no se borran si tienen imágenes (`force_delete` es false): vaciarlas antes.
