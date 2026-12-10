"""Servidor del filtro: ASGI sin framework, uvicorn delante, httpx hacia Anthropic.

Rutas: ``POST /v1/messages``, ``POST /v1/messages/count_tokens`` y
``GET /salud`` (sin autenticacion, para el healthcheck del compose). El resto, 404.

Flujo de una peticion (plan §3.2):

1. ``x-api-key`` == token interno, en tiempo constante. Despues se descarta.
2. ``anthropic-beta`` que no este permitida -> 400 SCHEMA.
3. Escaneo de la ida (escaneo.escanear_peticion). Si algo bloquea -> 400
   ``filtro_ia_*`` con capa, regla y ruta, nunca el valor. El SDK no reintenta
   un 400.
4. Se envia el cuerpo original (el dict que llego y se escaneo, sin
   normalizar, vuelto a serializar) con la llave real. Hacia Anthropic solo van
   ``content-type``, ``anthropic-version`` y ``x-api-key``: ``User-Agent`` y
   ``X-Stainless-*`` dicen el SO y la version de Python, y no hacen falta.
5. Se espera el estado HTTP de Anthropic. Si no es 200, se reenvia con
   ``retry-after`` y el cuerpo escaneado.
6. Stream 200: se mandan las cabeceras y pings mientras se acumula el stream
   entero; se escanea; se liberan los eventos originales o un ``event: error``.

Modo ``ensayo``: escanea y registra lo que habria hecho, y reenvia igual, pero
solo ``count_tokens`` (que no cuesta nada). ``/v1/messages`` responde 503: no
hay forma de mandar a inferencia algo que habria bloqueado.

La URL de Anthropic es una constante. Las pruebas inyectan otro cliente httpx.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, FrozenSet, List, Optional, Tuple

import httpx
from cases import CASES
from logs import get_logger

from filtro import acciones, escaneo, sse
from filtro.politica_sincrona import RUTA_CONTAR, RUTA_MENSAJES

UPSTREAM = "https://api.anthropic.com"
VERSION_POR_DEFECTO = "2023-06-01"
_VERSION = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#: cabeceras de Anthropic que vuelven a sfb (las registra en TurnLog.rate_limits)
_CABECERAS_DE_VUELTA = ("retry-after", "request-id", "content-type")
_PREFIJO_LIMITES = "anthropic-ratelimit-"

MODO_APLICAR = "aplicar"
MODO_ENSAYO = "ensayo"

#: en ensayo, lo que se reenvia aunque se habria bloqueado lleva esta cabecera.
#: La lee el canary: distingue "detecto y dejo pasar por ensayo" de "no detecto".
#: sfb no la mira (el SDK ignora cabeceras que no conoce).
CABECERA_VEREDICTO = b"x-filtro-veredicto"

#: Los textos que manda el canary (src/canary/cases.py, el mismo archivo que usa
#: el canary). Una peticion que es exactamente uno de ellos se registra como
#: canary_peticion / canary_hallazgo y no como peticion / hallazgo: los metric
#: filters de las alarmas (chd, sad-contexto...) miran solo los segundos, y el
#: canary manda PANes de prueba a proposito cada hora. Sigue escaneandose y
#: bloqueandose igual. Para tapar un PAN real habria que mandar el texto exacto
#: de un caso, que son PANes de prueba publicados.
_TEXTOS_CANARY = frozenset(texto for _, texto in CASES)


def _es_canary(ruta: str, cuerpo: Any) -> bool:
    if ruta != RUTA_CONTAR or not isinstance(cuerpo, dict) or set(cuerpo) != {"model", "messages"}:
        return False
    mensajes = cuerpo["messages"]
    if not (isinstance(mensajes, list) and len(mensajes) == 1 and isinstance(mensajes[0], dict)):
        return False
    texto = mensajes[0].get("content")
    return (set(mensajes[0]) == {"role", "content"} and mensajes[0]["role"] == "user"
            and isinstance(texto, str) and texto in _TEXTOS_CANARY)


#: tope de lineas de hallazgo por peticion en el log
MAX_LINEAS_HALLAZGO = 50

log = get_logger("filtro-ia")

Send = Callable[[Dict[str, Any]], Awaitable[None]]
Receive = Callable[[], Awaitable[Dict[str, Any]]]


@dataclass(frozen=True)
class Config:
    token_interno: str
    llave_anthropic: str
    modo: str = MODO_APLICAR
    betas_permitidas: FrozenSet[str] = frozenset()
    max_cuerpo: int = 8 * 1024 * 1024
    ping_cada: float = 15.0
    version_politicas: str = "sin-version"

    def __post_init__(self) -> None:
        if self.modo not in (MODO_APLICAR, MODO_ENSAYO):
            raise ValueError(f"FILTRO_MODO debe ser '{MODO_APLICAR}' o '{MODO_ENSAYO}'")
        if len(self.token_interno) < 32:
            raise ValueError("el token interno tiene que tener al menos 32 caracteres")
        if not self.llave_anthropic:
            raise ValueError("falta la llave de Anthropic")


def _leer_archivo(variable: str, por_defecto: str) -> str:
    ruta = os.environ.get(variable, por_defecto)
    with open(ruta, encoding="utf-8") as archivo:
        return archivo.read().strip()


def config_desde_entorno() -> Config:
    """Las dos credenciales llegan como archivos (secrets del compose, en tmpfs)."""
    betas = os.environ.get("FILTRO_BETAS_PERMITIDAS", "")
    return Config(
        token_interno=_leer_archivo("FILTRO_TOKEN_ARCHIVO", "/run/secrets/filtro_token"),
        llave_anthropic=_leer_archivo("FILTRO_LLAVE_ARCHIVO", "/run/secrets/anthropic_api_key"),
        modo=os.environ.get("FILTRO_MODO", MODO_APLICAR),
        betas_permitidas=frozenset(b.strip() for b in betas.split(",") if b.strip()),
        version_politicas=os.environ.get("FILTRO_POLITICAS_VERSION", "sin-version"),
    )


@dataclass
class Registro:
    """Lo que termina en la linea JSON de la peticion. Solo escalares."""
    request_id: str
    ruta_http: str
    inicio: float = field(default_factory=time.monotonic)
    datos: Dict[str, Any] = field(default_factory=dict)


def _respuesta_json(estado: int, cuerpo: bytes,
                    extra: Optional[List[Tuple[bytes, bytes]]] = None) -> Tuple[int, List, bytes]:
    cabeceras = [(b"content-type", b"application/json"),
                 (b"content-length", str(len(cuerpo)).encode())]
    return estado, cabeceras + (extra or []), cuerpo


def _cabeceras_de_vuelta(respuesta: httpx.Response) -> List[Tuple[bytes, bytes]]:
    salida: List[Tuple[bytes, bytes]] = []
    for nombre, valor in respuesta.headers.items():
        nombre = nombre.lower()
        if nombre in _CABECERAS_DE_VUELTA or nombre.startswith(_PREFIJO_LIMITES):
            salida.append((nombre.encode("latin-1"), valor.encode("latin-1")))
    if not any(n == b"content-type" for n, _ in salida):
        salida.append((b"content-type", b"application/json"))
    return salida


class Filtro:
    def __init__(self, config: Config, cliente: Optional[httpx.AsyncClient] = None) -> None:
        self.config = config
        self._cliente = cliente

    @property
    def cliente(self) -> httpx.AsyncClient:
        if self._cliente is None:
            self._cliente = httpx.AsyncClient(
                base_url=UPSTREAM,
                timeout=httpx.Timeout(connect=10.0, read=600.0, write=60.0, pool=10.0),
                follow_redirects=False,
            )
        return self._cliente

    # ------------------------------------------------------------------ ASGI

    async def __call__(self, scope: Dict[str, Any], receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._lifespan(receive, send)
            return
        if scope["type"] != "http":
            return
        metodo, ruta = scope["method"], scope["path"]
        if metodo == "GET" and ruta == "/salud":
            cuerpo = json.dumps({"estado": "ok", "modo": self.config.modo,
                                 "politicas": self.config.version_politicas}).encode()
            await self._enviar(send, *_respuesta_json(200, cuerpo))
            return
        if metodo != "POST" or ruta not in (RUTA_MENSAJES, RUTA_CONTAR):
            await self._enviar(send, *_respuesta_json(
                404, sse.cuerpo_error("not_found_error", "filtro-ia: ruta inexistente")))
            return

        registro = Registro(request_id="filtro_" + uuid.uuid4().hex, ruta_http=ruta)
        try:
            await self._peticion(scope, receive, send, registro)
        except Exception:  # noqa: BLE001 — un fallo propio nunca deja pasar nada
            log.exception("error interno", extra={"ctx_evento": "error_interno",
                                                  "ctx_request_id": registro.request_id})
            registro.datos.setdefault("veredicto", "error_interno")
            if not registro.datos.get("_cabeceras_enviadas"):
                await self._enviar(send, *_respuesta_json(
                    500, sse.cuerpo_error("api_error", "filtro-ia: error interno")))
            else:
                await self._cuerpo(send, sse.evento_error("api_error", "filtro-ia: error interno"), False)
        finally:
            self._registrar(registro)

    async def _lifespan(self, receive: Receive, send: Send) -> None:
        while True:
            mensaje = await receive()
            if mensaje["type"] == "lifespan.startup":
                log.info("arranque", extra={"ctx_evento": "arranque", "ctx_modo": self.config.modo,
                                            "ctx_politicas": self.config.version_politicas})
                await send({"type": "lifespan.startup.complete"})
            elif mensaje["type"] == "lifespan.shutdown":
                if self._cliente is not None:
                    await self._cliente.aclose()
                await send({"type": "lifespan.shutdown.complete"})
                return

    # ------------------------------------------------------------- peticion

    async def _peticion(self, scope: Dict[str, Any], receive: Receive, send: Send,
                        registro: Registro) -> None:
        cabeceras = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        datos = registro.datos
        datos["modo"] = self.config.modo

        if not hmac.compare_digest(cabeceras.get("x-api-key", "").encode(),
                                   self.config.token_interno.encode()):
            datos["veredicto"] = "no_autorizado"
            await self._enviar(send, *_respuesta_json(
                401, sse.cuerpo_error("authentication_error", "filtro-ia: token interno invalido")))
            return

        version = cabeceras.get("anthropic-version", VERSION_POR_DEFECTO)
        betas = [b.strip() for b in cabeceras.get("anthropic-beta", "").split(",") if b.strip()]
        no_permitidas = [b for b in betas if b not in self.config.betas_permitidas]
        if not _VERSION.match(version) or no_permitidas:
            regla = "esquema.beta" if no_permitidas else "esquema.cabecera"
            await self._rechazar(send, registro, escaneo.Resultado(
                hallazgos=[escaneo.Hallazgo(regla, "cabeceras", 1)]))
            return

        crudo = await self._leer_cuerpo(receive)
        if crudo is None:
            datos["veredicto"] = "demasiado_grande"
            await self._enviar(send, *_respuesta_json(
                413, sse.cuerpo_error("request_too_large", "filtro-ia: cuerpo demasiado grande")))
            return
        datos["bytes_entrada"] = len(crudo)

        try:
            cuerpo = json.loads(crudo)
        except (json.JSONDecodeError, UnicodeDecodeError):
            await self._rechazar(send, registro, escaneo.Resultado(
                hallazgos=[escaneo.Hallazgo("vl.schema.malformed", "$", 1)]))
            return
        if isinstance(cuerpo, dict) and isinstance(cuerpo.get("model"), str):
            datos["modelo"] = cuerpo["model"][:64]
        if _es_canary(registro.ruta_http, cuerpo):
            datos["_canary"] = True

        if self.config.modo == MODO_ENSAYO and registro.ruta_http == RUTA_MENSAJES:
            datos["veredicto"] = "ensayo_sin_inferencia"
            await self._enviar(send, *_respuesta_json(503, sse.cuerpo_error(
                "api_error", "filtro-ia en modo ensayo: solo se atiende count_tokens")))
            return

        resultado = await asyncio.to_thread(escaneo.escanear_peticion, cuerpo)
        self._registrar_hallazgos(registro, "peticion", resultado)

        if resultado.bloquea:
            if self.config.modo == MODO_APLICAR:
                await self._rechazar(send, registro, resultado)
                return
            datos["veredicto"] = "ensayo_bloquearia"
        else:
            datos["veredicto"] = "registrado" if resultado.hallazgos else "limpio"

        en_stream = registro.ruta_http == RUTA_MENSAJES and isinstance(cuerpo, dict) \
            and cuerpo.get("stream") is True
        datos["stream"] = en_stream
        await self._reenviar(send, registro, resultado.enviar, version, betas, en_stream)

    async def _leer_cuerpo(self, receive: Receive) -> Optional[bytes]:
        partes = bytearray()
        while True:
            mensaje = await receive()
            if mensaje["type"] == "http.disconnect":
                break
            partes.extend(mensaje.get("body", b""))
            if len(partes) > self.config.max_cuerpo:
                return None
            if not mensaje.get("more_body", False):
                break
        return bytes(partes)

    async def _rechazar(self, send: Send, registro: Registro, resultado: escaneo.Resultado) -> None:
        if not registro.datos.get("_hallazgos_registrados"):
            self._registrar_hallazgos(registro, "peticion", resultado)
        registro.datos["veredicto"] = "bloqueado"
        await self._enviar(send, *_respuesta_json(
            400, sse.cuerpo_error(resultado.tipo_error(), resultado.mensaje())))

    # --------------------------------------------------------------- reenvio

    async def _reenviar(self, send: Send, registro: Registro, enviar: Optional[dict],
                        version: str, betas: List[str], en_stream: bool) -> None:
        cabeceras = {
            "content-type": "application/json",
            "anthropic-version": version,
            "x-api-key": self.config.llave_anthropic,
            "accept-encoding": "identity",
        }
        if betas:
            cabeceras["anthropic-beta"] = ",".join(betas)
        contenido = json.dumps(enviar, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        peticion = self.cliente.build_request("POST", registro.ruta_http,
                                              headers=cabeceras, content=contenido)
        try:
            respuesta = await self.cliente.send(peticion, stream=True)
        except httpx.HTTPError as error:
            registro.datos["error_upstream"] = type(error).__name__
            registro.datos["estado_anthropic"] = 0
            await self._enviar(send, *_respuesta_json(502, sse.cuerpo_error(
                "api_error", "filtro-ia: no se pudo hablar con Anthropic")))
            return
        try:
            registro.datos["estado_anthropic"] = respuesta.status_code
            if respuesta.status_code == 200 and en_stream:
                await self._stream(send, registro, respuesta)
            else:
                await self._no_stream(send, registro, respuesta)
        finally:
            await respuesta.aclose()

    async def _no_stream(self, send: Send, registro: Registro, respuesta: httpx.Response) -> None:
        crudo = await respuesta.aread()
        estado = respuesta.status_code
        try:
            cuerpo = json.loads(crudo) if crudo else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            cuerpo = {"_crudo": crudo.decode("utf-8", errors="replace")}

        if estado == 200:
            contenido = cuerpo.get("content", []) if isinstance(cuerpo, dict) else cuerpo
            self._usage(registro, cuerpo.get("usage") if isinstance(cuerpo, dict) else None)
            if isinstance(cuerpo, dict) and "input_tokens" in cuerpo:
                registro.datos["tokens_entrada"] = cuerpo.get("input_tokens")
        else:
            contenido = cuerpo
        resultado = await asyncio.to_thread(escaneo.escanear_respuesta, contenido)
        self._registrar_hallazgos(registro, "respuesta", resultado)

        if resultado.bloquea and self.config.modo == MODO_APLICAR:
            registro.datos["pan_respuesta"] = len(resultado.bloqueantes)
            registro.datos["veredicto"] = "bloqueado_respuesta"
            if estado == 200:
                await self._enviar(send, *_respuesta_json(502, sse.cuerpo_error(
                    acciones.TIPO_ERROR_RESPUESTA, resultado.mensaje())))
                return
            # Un error de Anthropic que cita la entrada: se conserva el estado y el
            # tipo (para que sfb reintente o no igual que antes), sin el texto.
            tipo = cuerpo.get("error", {}).get("type", "api_error") if isinstance(cuerpo, dict) else "api_error"
            crudo = sse.cuerpo_error(tipo, "filtro-ia: mensaje de error retenido (" + resultado.mensaje() + ")")

        registro.datos["bytes_salida"] = len(crudo)
        cabeceras = _cabeceras_de_vuelta(respuesta)
        cabeceras = [(n, v) for n, v in cabeceras if n != b"content-length"]
        cabeceras.append((b"content-length", str(len(crudo)).encode()))
        if registro.datos.get("veredicto") == "ensayo_bloquearia":
            cabeceras.append((CABECERA_VEREDICTO, b"ensayo_bloquearia"))
        await self._enviar(send, estado, cabeceras, crudo)

    async def _stream(self, send: Send, registro: Registro, respuesta: httpx.Response) -> None:
        cabeceras = _cabeceras_de_vuelta(respuesta)
        cabeceras = [(n, v) for n, v in cabeceras if n != b"content-type"]
        cabeceras += [(b"content-type", b"text/event-stream; charset=utf-8"),
                      (b"cache-control", b"no-cache"),
                      (b"x-filtro-ia-id", registro.request_id.encode())]
        await send({"type": "http.response.start", "status": 200, "headers": cabeceras})
        registro.datos["_cabeceras_enviadas"] = True

        acumulado = bytearray()

        async def leer() -> None:
            async for parte in respuesta.aiter_raw():
                acumulado.extend(parte)

        tarea = asyncio.ensure_future(leer())
        try:
            while True:
                hechas, _ = await asyncio.wait({tarea}, timeout=self.config.ping_cada)
                if hechas:
                    break
                await self._cuerpo(send, sse.PING, True)
        except BaseException:
            tarea.cancel()
            raise

        if tarea.exception() is not None:
            registro.datos["error_upstream"] = type(tarea.exception()).__name__
            registro.datos["veredicto"] = "stream_cortado"
            await self._cuerpo(send, sse.evento_error(
                "api_error", "filtro-ia: se corto el stream de Anthropic"), False)
            return

        eventos = sse.separar_eventos(bytes(acumulado))
        armado = sse.reconstruir(eventos)
        self._usage(registro, armado.usage)
        if armado.error:
            registro.datos["error_en_stream"] = str(armado.error.get("type", ""))[:64]
        resultado = await asyncio.to_thread(escaneo.escanear_respuesta, armado.bloques)
        self._registrar_hallazgos(registro, "respuesta", resultado)

        if resultado.bloquea and self.config.modo == MODO_APLICAR:
            registro.datos["pan_respuesta"] = len(resultado.bloqueantes)
            registro.datos["veredicto"] = "bloqueado_respuesta"
            await self._cuerpo(send, sse.evento_error(
                acciones.TIPO_ERROR_RESPUESTA, resultado.mensaje()), False)
            return
        registro.datos["bytes_salida"] = len(acumulado)
        await self._cuerpo(send, bytes(acumulado), False)

    # ------------------------------------------------------------- utilidades

    @staticmethod
    async def _enviar(send: Send, estado: int, cabeceras: List[Tuple[bytes, bytes]], cuerpo: bytes) -> None:
        await send({"type": "http.response.start", "status": estado, "headers": cabeceras})
        await send({"type": "http.response.body", "body": cuerpo, "more_body": False})

    @staticmethod
    async def _cuerpo(send: Send, cuerpo: bytes, mas: bool) -> None:
        await send({"type": "http.response.body", "body": cuerpo, "more_body": mas})

    @staticmethod
    def _usage(registro: Registro, usage: Optional[Dict[str, Any]]) -> None:
        if not isinstance(usage, dict):
            return
        for origen, destino in (("input_tokens", "tokens_entrada"),
                                ("output_tokens", "tokens_salida"),
                                ("cache_read_input_tokens", "cache_lectura"),
                                ("cache_creation_input_tokens", "cache_escritura")):
            if isinstance(usage.get(origen), int):
                registro.datos[destino] = usage[origen]

    def _registrar_hallazgos(self, registro: Registro, fase: str, resultado: escaneo.Resultado) -> None:
        registro.datos["_hallazgos_registrados"] = True
        conteo = registro.datos.setdefault("_conteo", {})
        for indice, hallazgo in enumerate(resultado.hallazgos):
            clave = ("bloq_" if hallazgo.bloquea else "reg_") + hallazgo.clase.lower()
            if fase == "respuesta":
                clave = "resp_" + clave
            conteo[clave] = conteo.get(clave, 0) + 1
            if indice < MAX_LINEAS_HALLAZGO:
                log.info("hallazgo", extra={
                    "ctx_evento": "canary_hallazgo" if registro.datos.get("_canary") else "hallazgo",
                    "ctx_request_id": registro.request_id,
                    "ctx_fase": fase, "ctx_capa": hallazgo.capa, "ctx_regla": hallazgo.regla,
                    "ctx_ruta": hallazgo.ruta, "ctx_detalle": hallazgo.detalle,
                    "ctx_accion": hallazgo.accion, "ctx_clase": hallazgo.clase,
                    "ctx_modo": self.config.modo})

    def _registrar(self, registro: Registro) -> None:
        datos = {k: v for k, v in registro.datos.items() if not k.startswith("_")}
        extra = {f"ctx_{k}": v for k, v in datos.items()}
        for clave, valor in registro.datos.get("_conteo", {}).items():
            extra[f"ctx_{clave}"] = valor
        extra.update({
            "ctx_evento": "canary_peticion" if registro.datos.get("_canary") else "peticion",
            "ctx_request_id": registro.request_id,
            "ctx_ruta_http": registro.ruta_http,
            "ctx_politicas": self.config.version_politicas,
            "ctx_duracion_ms": int((time.monotonic() - registro.inicio) * 1000),
        })
        log.info("peticion", extra=extra)


def crear_app() -> Filtro:
    return Filtro(config_desde_entorno())


def main() -> None:
    import uvicorn

    uvicorn.run(crear_app(), host=os.environ.get("FILTRO_HOST", "0.0.0.0"),  # noqa: S104
                port=int(os.environ.get("FILTRO_PUERTO", "8080")),
                log_config=None, access_log=False, server_header=False, date_header=False,
                proxy_headers=False, lifespan="on")


if __name__ == "__main__":
    main()
