"""Dobles para las pruebas del filtro: un Anthropic falso y un servidor en hilo.

El Anthropic falso es un httpx.MockTransport: registra lo que le llega y
responde lo que cada prueba le guiona. No hay red.
"""
import asyncio
import copy
import json
import os
import socket
import sys
import threading
import time
from contextlib import contextmanager

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

import httpx  # noqa: E402

from filtro import servidor  # noqa: E402

TOKEN = "t" * 40
LLAVE = "llave-real-de-prueba-que-no-existe-0000"

FALLOS = []


def ck(nombre, condicion, detalle=""):
    print(("  OK   " if condicion else "  FALLA ") + nombre
          + ("" if condicion else f"  <- {detalle}"))
    if not condicion:
        FALLOS.append(nombre)


def terminar():
    print()
    if FALLOS:
        print(f"{len(FALLOS)} fallos")
        sys.exit(1)
    print("todo OK")


# --------------------------------------------------------------------------
# Formas reales de sfb (plan §1.1)
# --------------------------------------------------------------------------

TOOLS = [{
    "name": "corpus_siblings",
    "description": "Rows of the Reference Corpus for the same fee family.",
    "input_schema": {"type": "object", "properties": {"family": {"type": "string"},
                                                      "limit": {"type": "integer"}},
                     "required": ["family"]},
}]

FIRMA = "EqQBCkYIBxgCKkBzZXQgb2YgcmFuZG9tIGJ5dGVzIDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MA=="


def cuerpo_sfb(texto_usuario="Infer the configuration of fee 2CB4111.", stream=True, **extra):
    cuerpo = {
        "model": "claude-sonnet-5-5",
        "max_tokens": 32000,
        "system": [{"type": "text", "text": "You infer fee configuration.",
                    "cache_control": {"type": "ephemeral"}}],
        "tools": TOOLS,
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": texto_usuario}]},
            {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "Look up siblings.", "signature": FIRMA},
                {"type": "text", "text": "Checking the corpus."},
                {"type": "tool_use", "id": "toolu_01A", "name": "corpus_siblings",
                 "input": {"family": "cross-border", "limit": 5}, "caller": {"type": "direct"}},
            ]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_01A", "content": "3 rows: USD 0.0150",
                 "cache_control": {"type": "ephemeral"}}]},
        ],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "high"},
    }
    if stream:
        cuerpo["stream"] = True
    cuerpo.update(extra)
    return copy.deepcopy(cuerpo)


# --------------------------------------------------------------------------
# Streams de Anthropic
# --------------------------------------------------------------------------

def evento(nombre, datos):
    return f"event: {nombre}\ndata: {json.dumps(datos)}\n\n".encode()


def stream_texto(texto="The fee applies to cross-border debit.", thinking="ok", con_tool=False):
    partes = [
        evento("message_start", {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 120, "output_tokens": 1,
                      "cache_read_input_tokens": 100, "cache_creation_input_tokens": 0}}}),
        evento("ping", {"type": "ping"}),
        evento("content_block_start", {"type": "content_block_start", "index": 0,
                                       "content_block": {"type": "thinking", "thinking": "", "signature": ""}}),
        evento("content_block_delta", {"type": "content_block_delta", "index": 0,
                                       "delta": {"type": "thinking_delta", "thinking": thinking}}),
        evento("content_block_delta", {"type": "content_block_delta", "index": 0,
                                       "delta": {"type": "signature_delta", "signature": FIRMA}}),
        evento("content_block_stop", {"type": "content_block_stop", "index": 0}),
        evento("content_block_start", {"type": "content_block_start", "index": 1,
                                       "content_block": {"type": "text", "text": ""}}),
        evento("content_block_delta", {"type": "content_block_delta", "index": 1,
                                       "delta": {"type": "text_delta", "text": texto[:10]}}),
        evento("content_block_delta", {"type": "content_block_delta", "index": 1,
                                       "delta": {"type": "text_delta", "text": texto[10:]}}),
        evento("content_block_stop", {"type": "content_block_stop", "index": 1}),
    ]
    stop = "end_turn"
    if con_tool:
        stop = "tool_use"
        partes += [
            evento("content_block_start", {"type": "content_block_start", "index": 2,
                                           "content_block": {"type": "tool_use", "id": "toolu_02",
                                                             "name": "corpus_siblings", "input": {},
                                                             "caller": {"type": "direct"}}}),
            evento("content_block_delta", {"type": "content_block_delta", "index": 2,
                                           "delta": {"type": "input_json_delta", "partial_json": '{"family": "cro'}}),
            evento("content_block_delta", {"type": "content_block_delta", "index": 2,
                                           "delta": {"type": "input_json_delta", "partial_json": 'ss-border"}'}}),
            evento("content_block_stop", {"type": "content_block_stop", "index": 2}),
        ]
    partes += [
        evento("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                 "usage": {"output_tokens": 42}}),
        evento("message_stop", {"type": "message_stop"}),
    ]
    return partes


CABECERAS_ANTHROPIC = {
    "content-type": "text/event-stream; charset=utf-8",
    "request-id": "req_falso_1",
    "anthropic-ratelimit-requests-limit": "50",
    "anthropic-ratelimit-requests-remaining": "49",
    "anthropic-organization-id": "org-que-no-debe-volver",
}


class AnthropicFalso:
    """Guion: lista de (estado, cabeceras, partes, pausa_entre_partes)."""

    def __init__(self):
        self.peticiones = []
        self.guion = []

    def responder(self, estado=200, partes=None, cabeceras=None, pausa=0.0):
        self.guion.append((estado, cabeceras or dict(CABECERAS_ANTHROPIC), partes or stream_texto(), pausa))

    def transporte(self):
        return httpx.MockTransport(self._manejar)

    async def _manejar(self, peticion: httpx.Request) -> httpx.Response:
        cuerpo = await peticion.aread()
        self.peticiones.append({"ruta": peticion.url.path, "cabeceras": dict(peticion.headers),
                                "cuerpo": json.loads(cuerpo) if cuerpo else None, "crudo": cuerpo})
        if not self.guion:
            if peticion.url.path.endswith("count_tokens"):
                return httpx.Response(200, json={"input_tokens": 77})
            self.responder()
        estado, cabeceras, partes, pausa = self.guion.pop(0)

        async def flujo():
            for parte in partes:
                if pausa:
                    await asyncio.sleep(pausa)
                yield parte

        return httpx.Response(estado, headers=cabeceras, content=flujo())


def crear_filtro(falso, **config):
    opciones = {"token_interno": TOKEN, "llave_anthropic": LLAVE}
    opciones.update(config)
    cliente = httpx.AsyncClient(base_url=servidor.UPSTREAM, transport=falso.transporte())
    return servidor.Filtro(servidor.Config(**opciones), cliente=cliente)


async def pedir(filtro, ruta, cuerpo=None, cabeceras=None, crudo=None, metodo="POST"):
    base = {"x-api-key": TOKEN, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    base.update(cabeceras or {})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=filtro), base_url="http://filtro") as c:
        contenido = crudo if crudo is not None else (json.dumps(cuerpo).encode() if cuerpo is not None else b"")
        return await c.request(metodo, ruta, headers=base, content=contenido)


@contextmanager
def servidor_en_hilo(app):
    """uvicorn de verdad en un puerto libre, para el SDK y el canary."""
    import uvicorn

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    config = uvicorn.Config(app, host="127.0.0.1", port=puerto, log_config=None,
                            access_log=False, lifespan="off")
    srv = uvicorn.Server(config)
    hilo = threading.Thread(target=srv.run, daemon=True)
    hilo.start()
    limite = time.time() + 10
    while not srv.started and time.time() < limite:
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{puerto}"
    finally:
        srv.should_exit = True
        hilo.join(timeout=5)
