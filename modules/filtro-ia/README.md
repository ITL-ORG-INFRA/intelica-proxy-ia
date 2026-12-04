# modules/filtro-ia — módulo de Terraform del filtro síncrono

Módulo con los recursos AWS de `filtro-ia`: la EC2 donde corren `filtro-ia`, `relay-bd` y `sfb-cat-ai` en Docker Compose, y lo que necesita alrededor. Qué es el filtro y por qué: [`docs/FILTRO-SINCRONO.md`](../../docs/FILTRO-SINCRONO.md).

**Este repo no aplica nada.** Acá no hay provider, backend, state ni tfvars. Lo instancia `intelica-portal-infra` (`module "filtro_ia"`), fijado a un tag de este repo, y los recursos quedan en el state de portal-infra. Se despliegan con su pipeline: plan al mergear y `/deploy dev`. Es el mismo reparto que el resto de proxy-ia ([`docs/FRONTERA-CON-TERRAFORM.md`](../../docs/FRONTERA-CON-TERRAFORM.md)): portal-infra es dueño de los recursos, y este repo, del código, las imágenes y la definición del módulo.

## Cómo se usa

En portal-infra (`main.tf`):

```hcl
module "filtro_ia" {
  count  = try(var.filtro_ia.enabled, false) ? 1 : 0
  source = "git::ssh://git@github.com/ITL-ORG-INFRA/intelica-proxy-ia.git//modules/filtro-ia?ref=v1.1.0"

  global_tags          = var.filtro_ia.global_tags # apid = proxy-ia
  cost_center          = var.filtro_ia.cost_center # CUOTAS
  prefix_resource_name = var.filtro_ia.prefix_resource_name
  stack_number         = var.filtro_ia.stack_number
  vpc_id               = var.vpc_id
  subnet_id            = var.filtro_ia.subnet_id
  denver_sg_id         = aws_security_group.database_sg_denver.id
  denver_ip            = var.filtro_ia.denver_ip
  sns_topic_arn        = module.proxy_ia[0].alarms_topic_arn
  github_oidc_sub      = var.filtro_ia.github_oidc_sub
}
```

El módulo usa `docker/host/` de este mismo repo: son los scripts y las unidades systemd que van en el user_data. Por eso se consume desde el repo entero, con `//modules/filtro-ia`, y no se copia a otro lado.

**Versiones.** Un cambio al módulo o a `docker/host/` se mergea a main y se publica con un tag `vX.Y.Z` de este repo. portal-infra sube el `?ref=` en un PR, y su plan muestra qué cambia. Un cambio en `docker/host/` **reemplaza la EC2** (`user_data_replace_on_change`), y el freno de destroy de portal-infra lo para hasta que se revise.

## Entradas

| Variable | Default | Qué es |
|---|---|---|
| `global_tags` | — | `coid`, `assetid`, `apid`, `env`. Van en cada recurso y pisan los `default_tags` de portal-infra, que dicen `apid = portal` |
| `cost_center` | — | `c_cost`, en MAYÚSCULAS |
| `prefix_resource_name`, `stack_number` | — | `itl-0003-proxy-ia-dev`, `03` |
| `vpc_id`, `subnet_id` | — | Subred privada (sale por el NAT) |
| `denver_sg_id`, `denver_ip` | — | SG e IP de AMZ-DENVER-DEV. Se le agrega una regla 1433 desde el SG del filtro |
| `acceso_vpn_sg_ids` | `[]` | SG de origen que llegan al filtro por HTTP en el 8080 (los nodos de Pritunl). Vacío: sin entrada. Ver "sfb desde una laptop con la VPN" |
| `sns_topic_arn` | — | Topic de alarmas de proxy-ia |
| `github_oidc_sub` | — | `sub` del rol OIDC del CI de este repo (environment `dev`) |
| `instance_type`, `root_volume_gb` | `t3.small`, `30` | Lo aprobado el 2026-11-30 |
| `horario` | L–V 08:00–20:00, Lima | Encendido y apagado por EventBridge Scheduler |
| `log_retention_days` | `90` | |
| `ami_ssm_parameter`, `compose_version`, `compose_sha256` | AL2023, `v5.8.1` y su sha256 | |

Salidas: `instancia_id`, `repos_ecr`, `secretos`, `log_group`, `rol_ci_arn`, `sg_filtro`, `url_vpn` (solo con `acceso_vpn_sg_ids`).

## Qué crea (37 recursos, todos en portal-dev, eu-south-2)

| Recurso | Nombre |
|---|---|
| EC2 t3.small, AL2023, sin IP pública, IMDSv2 hop 1, créditos `standard`, gp3 de 30 GB cifrado | `itl-0003-proxy-ia-dev-ec2-filtro-ia-03` |
| SG sin entrada; salida por 443 y por 1433 a Denver Dev | `itl-0003-proxy-ia-dev-sg-ec2-filtro-ia-03` |
| **Regla nueva en el SG de Denver Dev**: 1433 desde el SG del filtro | `itl-0003-proxy-ia-dev-sg-denver-filtro-ia-03` |
| Con `acceso_vpn_sg_ids`: una regla de entrada 8080 por SG de origen | `itl-0003-proxy-ia-dev-sg-ec2-filtro-ia-03-entrada-8080-<sg>` |
| Rol + instance profile: SSM, sus 3 secretos, sus 3 ECR, su log group | `itl-0003-proxy-ia-dev-role-ec2-filtro-ia-03` |
| 3 secretos vacíos | `…-secret-filtro-ia-anthropic-03`, `…-secret-filtro-ia-sfb-conexiones-03`, `…-secret-filtro-ia-token-03` |
| 3 ECR inmutables con escaneo y lifecycle | `…-ecr-filtro-ia-03`, `…-ecr-relay-bd-03`, `…-ecr-sfb-cat-ai-03` |
| Log group (90 días) + 6 metric filters + 6 alarmas al topic de proxy-ia | `/aws/ec2/itl-0003-proxy-ia-dev-ec2-filtro-ia-03` |
| 2 schedules (L–V a las 08:00 y a las 20:00, Lima) + su rol | `…-sch-filtro-ia-start-03`, `…-sch-filtro-ia-stop-03`, `…-role-sch-filtro-ia-03` |
| Rol OIDC del CI de este repo (solo push a las 3 ECR, environment `dev`) | `…-role-ci-filtro-ia-03` |

## Costo (aprobado el 2026-11-30, opción A)

US$11,40/mes en total (US$137/año), con precio de lista de eu-south-2. Lo aprobado fueron US$11,00; el secreto del token (v1.3.0) suma US$0,40:

| | US$/mes |
|---|---|
| EC2 t3.small, L–V de 08:00 a 20:00 (261 h) | 5,95 |
| gp3 de 30 GB (se cobra también con la EC2 apagada) | 2,64 |
| 3 secretos | 1,20 |
| 6 alarmas | 0,60 |
| Logs (~1 GB/mes), ECR (~3 GB), NAT (~3 GB) | 1,01 |

Centro de costos `CUOTAS`. A los 30 días del despliegue se compara con lo facturado. El freno de costo de portal-infra calcula la EC2 a 730 h (unos US$19/mes con el disco), así que no llega a los US$50.

## Probar el módulo

Sin tocar AWS. Lo corre también `.github/workflows/filtro.yml`:

```bash
cd modules/filtro-ia && terraform init -backend=false && terraform validate
```

```bash
terraform test -var-file=tests/dev.tfvars
```

```bash
tflint --init && tflint --var-file=tests/dev.tfvars
```

`tests/plan.tftest.hcl` hace un plan con un provider de AWS simulado y revisa IMDSv2, el tipo de instancia, los tags, el horario, la regla de Denver, que las ECR sean inmutables y el destino de las alarmas.

## Desplegar

1. Merge en este repo y tag `vX.Y.Z` sobre main.
2. PR en portal-infra con el `?ref=` nuevo. Al mergear, su pipeline hace el plan de dev y abre el issue de deploy.
3. `/deploy dev` en ese issue, después de revisar el plan.

### Después del `/deploy dev` de portal-infra

1. **Cargar la llave de Anthropic** (D6: una llave nueva de un workspace propio `filtro-ia-dev`, con tope de gasto). En la consola de Secrets Manager → `itl-0003-proxy-ia-dev-secret-filtro-ia-anthropic-03` → *Retrieve secret value* → *Set secret value* → texto plano con la llave.
2. **Cargar las conexiones de sfb** en `itl-0003-proxy-ia-dev-secret-filtro-ia-sfb-conexiones-03`, como JSON. El servidor es `relay-bd`, no la IP de Denver:
   ```json
   {
     "FEE_INFERENCE_DB_CONNECTION_STRING": "Driver={ODBC Driver 18 for SQL Server};Server=relay-bd,1433;Database=<base de sfb>;Uid=<login>;Pwd=<clave>;Encrypt=yes;TrustServerCertificate=yes",
     "FEE_INFERENCE_LEGACY_CONNECTION_STRING": "Driver={ODBC Driver 18 for SQL Server};Server=relay-bd,1433;Database=ASSOCINV;Uid=<login de solo lectura>;Pwd=<clave>;Encrypt=yes;TrustServerCertificate=yes"
   }
   ```
   `TrustServerCertificate=yes` porque el nombre `relay-bd` no coincide con el certificado de Denver; el TLS sigue siendo de punta a punta (el relay no lo abre). En Linux no hay `Trusted_Connection`: hace falta un login SQL. Si la base propia de sfb todavía no existe, poner igual las dos claves: el filtro arranca sin ellas, sfb no.
3. **Cargar el token interno** en `itl-0003-proxy-ia-dev-secret-filtro-ia-token-03`, texto plano: 64 caracteres hexadecimales, por ejemplo la salida de `openssl rand -hex 32`. Es el `x-api-key` que acepta el filtro: lo usan sfb en la EC2, el canary y quien llama desde la VPN. Va en un secreto aparte para que a quien se le da el token no se le den la llave de Anthropic ni las credenciales de Denver. Si queda vacío, o el valor no tiene esa forma, la EC2 genera uno al azar en cada arranque (y lo avisa en el journal de `filtro-ia-secretos`).
4. **Reiniciar la EC2** (o, por SSM, `sudo systemctl restart filtro-ia-secretos docker`) para que lea los secretos. Hay que reiniciar también `docker`: el filtro lee el token solo al arrancar.
5. **Variable del CI** de este repo: GitHub → Settings → Environments → `dev` → Variables → `AWS_ROLE_FILTRO` = output `filtro_ia_rol_ci_arn` de portal-infra. Después, *Run workflow* de `filtro-ia` en main para subir las imágenes.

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

`--sfb` es opcional: sin imagen de sfb, el filtro y el relay se despliegan igual.

El primer despliegue queda en **modo ensayo**: el filtro escanea y registra, solo atiende `count_tokens` y `/v1/messages` responde 503. Con el filtro en ensayo se corre el ensayo T6:

```bash
sudo sfb infer --dry-run --count-tokens <argumentos de la familia>
```

Con el conteo por regla de los eventos `hallazgo` del log group (0 en las reglas que bloquean), se pasa a aplicar:

```bash
sudo filtro-ia-desplegar --modo aplicar
```

Otros: `sudo filtro-ia-desplegar --estado`, `sudo filtro-ia-desplegar --volver` (tags anteriores).

**Red dentro de la EC2** (`docker/host/filtro-ia-red.sh`): los contenedores no llegan a 10/8, 172.16/12, 192.168/16 ni a IMDS. Las excepciones son el relay a Denver (`10.12.3.127:1433`) y el filtro al **DNS de la VPC** (`10.12.0.2:53`): el DNS embebido de Docker reenvía desde la red del contenedor, y sin esa regla el filtro no resuelve `api.anthropic.com`. Los logs de los contenedores los manda Docker desde el host al VPC endpoint de CloudWatch Logs, cuyo SG tiene que dejar entrar al SG del filtro (en portal-infra: `aws_vpc_security_group_ingress_rule.logs_endpoint_desde_filtro_ia`).

Las guías y snippets de sfb van en `/srv/sfb/datos/{guias,snippets}` (son confidenciales: no van a la imagen ni a S3 público). Ojo: si cambian los scripts del host, Terraform **reemplaza** la EC2 (`user_data_replace_on_change`) y `/srv/sfb` se pierde.

## sfb desde una laptop con la VPN (solo dev, HTTP)

Con `acceso_vpn_sg_ids = ["sg-0aa6d55bd394447f6"]` (los nodos de Pritunl, el mismo origen que ya tiene el SG de Denver Dev), sfb puede correr en una laptop conectada a la VPN y mandar sus llamadas a Anthropic **a través del filtro**:

```
laptop (Pritunl) -> nodo de Pritunl (NAT) -> TGW -> EC2:8080 -> filtro-ia -> api.anthropic.com
```

- **Token:** el filtro exige el token interno en `x-api-key`. Sale del secreto `itl-0003-proxy-ia-dev-secret-filtro-ia-token-03` y no cambia al apagar y prender la EC2. Se lee con un perfil de portal-dev, sin entrar por SSM (`secretsmanager get-secret-value --secret-id <secreto> --region eu-south-2 --query SecretString --output text`) y va en `ANTHROPIC_API_KEY` de la laptop. Para rotarlo: valor nuevo en el secreto y, por SSM, `sudo systemctl restart filtro-ia-secretos docker`. Si el secreto está vacío, el token es al azar y cambia en cada arranque (`sudo cat /run/filtro-ia/filtro_token`).
- **URL:** el output `url_vpn` (`http://<IP privada>:8080`). Cambia si la EC2 se reemplaza.
- **En la laptop:** `ANTHROPIC_BASE_URL=<url_vpn>`, `ANTHROPIC_API_KEY=<token>` y las cadenas de conexión a Denver Dev de siempre (directo, no por `relay-bd`).
- **Prueba rápida:** `curl -s <url_vpn>/salud` responde sin token; cualquier otra ruta sin token da 401.

Límites de esta versión, para una prueba de dev y no para analistas:
- **HTTP sin cifrar** entre el nodo de Pritunl y la EC2 (dentro de AWS; el tramo por internet lo cifra la VPN). El prompt viaja en claro antes de que el filtro lo revise. Antes de usarlo con datos reales: HTTPS y un token por persona.
- **Un solo token para todos**, el mismo que usan sfb en la EC2 y el canary: el log no distingue quién llamó, y quien tiene permiso de leer el secreto lo tiene. Revocar a una persona es rotarlo para todos.
- **El filtro no es la única salida a Anthropic** mientras existan otras llaves de la organización: con la VPN activa, la laptop sigue saliendo a internet.

## Verificar (T7 y T11, después del deploy)

- EC2 con IMDSv2 hop 1, `standard`, sin IP pública, en `subnet-0c353ee340c3da15e` y con los 5 tags; las 2 schedules; la regla de Denver; secretos, ECR y alarmas con sus tags (`aws_api`, `resourcegroupstaggingapi GetResources`).
- El plan siguiente de portal-infra en dev: sin cambios en `module.filtro_ia`.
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
- Toda la infra: en portal-infra, `enabled = false` en el bloque `filtro_ia` de `terraform.dev.tfvars` y `/deploy dev --allow-destructive`, revisando el plan. Borra la EC2, el SG, los roles, los secretos (7 días de recuperación), las ECR y la regla de Denver. No hay datos que perder salvo `/srv/sfb`. Las ECR con imágenes no se borran si tienen imágenes (`force_delete` es false): vaciarlas antes.
- Una versión nueva del módulo que salió mal: en portal-infra, volver el `?ref=` al tag anterior y `/deploy dev`.
