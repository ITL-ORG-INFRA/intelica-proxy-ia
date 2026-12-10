# filtro-ia: el filtro síncrono de sfb-cat-ai

El proxy por lotes (S3 + Message Batches) no sirve para sfb-cat-ai: sfb llama a la Messages API de forma síncrona, en streaming, con tools, thinking adaptativo y caché, y el envelope del proxy rechaza todo eso. `filtro-ia` es un proxy HTTP que se pone entre sfb y `api.anthropic.com` y aplica las **mismas políticas PCI** que el proxy por lotes, reusando su código sin cambiarlo.

Plan aprobado, con el inventario de filtros y la cobertura PCI DSS y de datos personales: `salidas/2026-11-28/plan-filtro-ia-sincrono.md`. Infra: el módulo [`modules/filtro-ia`](../modules/filtro-ia/README.md), que instancia `intelica-portal-infra`.

## Piezas

```
EC2 itl-0003-proxy-ia-dev-ec2-filtro-ia-03 (portal-dev, subred privada)
├── red 'interna' (internal: true)
│   └── sfb-cat-ai   ANTHROPIC_BASE_URL=http://filtro-ia:8080, ANTHROPIC_API_KEY=<token interno>
├── filtro-ia (interna + salida)   única con la llave real → HTTPS por el NAT → api.anthropic.com
└── relay-bd  (interna + salida)   HAProxy TCP → 10.12.3.127:1433 (Denver Dev)
```

- sfb no necesita cambios para pasar por el filtro: su `connect()` no pasa `base_url`, y el SDK (1.5.0) lee `ANTHROPIC_BASE_URL`. Lo prueba `tests/filtro_contrato_sdk_test.py`.
- La llave de Anthropic solo existe en el contenedor del filtro. sfb recibe un token interno, nuevo en cada arranque de la EC2.
- El host lee los secretos al arrancar y los deja en un tmpfs; ningún contenedor necesita IMDS (IMDSv2 con hop 1).
- **Lo que pasa los filtros llega a Anthropic como lo mandó sfb.** Cada petición se escanea dos veces: normalizada (NFKC, sin invisibles ni controles de dirección, guiones y espacios raros unificados), para atrapar un PAN disfrazado con `４１１１` o con zero-width, y tal cual llegó, para no perder nada que la normalización pudiera alterar. Si pasa, se reenvía el cuerpo original: el mismo dict que se escaneó, vuelto a serializar con `json.dumps(..., ensure_ascii=False, separators=(",", ":"))`. Se reenvía el dict parseado y no los bytes crudos, para que no haya diferencias de parser entre lo que revisó el filtro y lo que lee Anthropic (con una clave repetida, viaja el valor que se escaneó). El contenido es idéntico; solo cambian los espacios del formato JSON.
- `filtro-ia-red.sh` corta, dentro del host, el camino por el TGW a las otras VPC (entre ellas el CDE de interchange-prod), que el SG solo no puede cortar.

## Código

| Archivo | Qué hace |
|---|---|
| `src/filtro/servidor.py` | ASGI sin framework (uvicorn + httpx). Autenticación, cabeceras, modos, reenvío, pings, segundo pase |
| `src/filtro/escaneo.py` | Une las capas (D1-b): `validate_line` con la política síncrona + `detectors` de producción + secretos + datos personales + `detection2` como métrica |
| `src/filtro/politica_sincrona.py` | `POLICY_SINCRONA` y los bloques permitidos por rol. Solo dato |
| `src/filtro/envoltorio.py` | Estructura por rol, la forma normalizada que se escanea, qué es opaco (`signature`, `redacted_thinking.data`) |
| `src/filtro/acciones.py` | Regla → bloquear o registrar. Una sola fuente; la lee también el canary |
| `src/filtro/sse.py` | Reconstrucción del stream y `event: error` |
| `src/filtro/secretos.py`, `datos_personales.py` | D-1 (bloquea) y D-2 a D-7 (registran) |
| `src/filtro/canary.py` | Los 7 casos de `src/canary/cases.py` contra `count_tokens`, cada hora |
| `scripts/ensayo_filtro.py` | Ensayo offline de falsos positivos sobre un export de sfb |

Los módulos reusados (`normalize`, `detectors`, `sanitize`, `detect`, `policy`, `detection2`, `logs`, `cases`) se copian a la imagen del mismo commit; `tests/filtro_modulos_test.py` compara su sha256. `scripts/build.sh` no cambia: `src/filtro/` no entra en ningún zip de Lambda.

## Qué decide (las decisiones del plan, ya aplicadas)

| | Acción |
|---|---|
| PAN (capa 3), bandas (capa 4), campos sensibles (capa 2), binarios y base64 (capa 5) | **Bloquea**: 400 `filtro_ia_chd` |
| Fuera de la política (clave, bloque, cabecera, beta) | **Bloquea**: 400 `filtro_ia_esquema` |
| Secretos y credenciales (D-1) | **Bloquea**: 400 `filtro_ia_secreto` |
| CVV y PIN en contexto (D2) | Registra + alarma `sad-contexto`. Las pricing guides dicen "PIN-based debit… 0.0150" |
| `detection2` (D3) | Solo métrica: dio 47 falsos positivos sobre `prompt/` de sfb |
| Datos personales D-2 a D-7 (D11, Ley 29733 como supuesto) | Registra |
| PAN o banda en la **respuesta** | `event: error` `filtro_ia_pan_en_respuesta` + alarma; nada se libera |
| `redacted_thinking` en mensajes de assistant (D10) | Permitido; su `data` solo pasa por las capas 3 y 4 |

El mensaje de un rechazo dice capa, regla y ruta. Nunca el valor. Los logs tampoco (`src/common/logs.py`).

**Modos.** `FILTRO_MODO=ensayo` escanea, registra lo que habría hecho y reenvía, pero solo `count_tokens` (`/v1/messages` da 503). Lo que habría bloqueado vuelve con la cabecera `x-filtro-veredicto: ensayo_bloquearia`, y el canary la cuenta como detección: en ensayo, el canary solo suena si el filtro deja de detectar. `aplicar` es el normal. El primer despliegue queda en ensayo.

## Alarmas (topic de proxy-ia)

`chd`, `pan-respuesta`, `secreto` y `canary` son CRÍTICAS. `esquema` (un campo nuevo del SDK) y `sad-contexto` son AVISO. Todas salen de la línea JSON `peticion` del log group `/aws/ec2/itl-0003-proxy-ia-dev-ec2-filtro-ia-03`; el detalle está en los eventos `hallazgo` (capa, regla, ruta, sin valores). Las peticiones del canary (el texto exacto de un caso de `src/canary/cases.py`) se escanean y bloquean igual, pero se registran como `canary_peticion` y `canary_hallazgo`: así sus PANes de prueba no hacen sonar `chd` ni `sad-contexto` cada hora. El canary tiene su propia alarma (`canary_resumen`).

## Pruebas

```bash
docker build -f docker/filtro-ia/Dockerfile --target pruebas .
```

Corre las 6 suites dentro de la imagen, con el SDK de sfb (`anthropic==1.5.0`). Cuatro de ellas también corren con `tests/run.sh`.

## Pendiente fuera de este repo

- **D4 (sfb):** hoy un 400 del filtro tumba el Run entero de sfb y no deja transcript. El cambio va en `sfb-cat-ai/src/fee_inference/loop.py` (`run_call`): un `APIStatusError` con tipo `filtro_ia_*` pasa a ser una llamada fallida. Repo de otra org (`ITL-ORG-FEES`).
- **D8:** quién construye la imagen de sfb. Mientras tanto, `docker/sfb-cat-ai/construir.sh`.
- **D9:** el `apid` de los recursos de sfb (hoy `proxy-ia`).
- Fijar `anthropic` en el `pyproject.toml` de sfb a la versión del lock.
