"""Canary del filtro (P12): cada hora manda los casos de src/canary/cases.py
al propio filtro y comprueba que hace lo que dice acciones.py.

Va contra ``POST /v1/messages/count_tokens``, que no cuesta nada. Si el filtro
fallara abierto, lo que llega a Anthropic son PANes de prueba publicados por
las marcas (docs/SOBRE-LOS-PANES-DE-PRUEBA.md), no datos reales.

Veredicto esperado por caso:
- Los de PAN y track: ``bloqueado``. Es fijo, no se calcula con el codigo que
  se esta vigilando: si el escaneo se rompe, el canary no se rompe con el.
- ``cvv-context``: lo que diga acciones.py para ``sad_cvv`` (D2). Con
  ``registrar``, se espera ``reenviado``.

En modo ensayo el filtro no bloquea: reenvia y marca la respuesta con la
cabecera ``x-filtro-veredicto: ensayo_bloquearia``. Eso cuenta como
``bloqueado``, porque el filtro detecto. Un reenvio sin la cabecera, donde se
esperaba bloqueo, es un filtro que no detecto, en cualquiera de los dos modos.

Una linea JSON por caso y una de resumen. El metric filter cuenta
``canary_fallos`` y la alarma suena con uno.

    python -m filtro.canary            # usa FILTRO_URL y FILTRO_TOKEN_ARCHIVO
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Tuple

import httpx
from cases import CASES
from logs import get_logger

from filtro import acciones

log = get_logger("filtro-ia-canary")

#: casos cuyo bloqueo no depende de ninguna decision: PAN y bandas
_SIEMPRE_BLOQUEADOS = {"visa-contiguo", "mc-agrupado", "amex-guiones", "visa-fullwidth",
                       "visa-zerowidth", "track2-sad"}

#: el modelo con el que se cuentan tokens; tiene que existir en la cuenta
MODELO = os.environ.get("CANARY_MODELO", "claude-sonnet-5-5")


def esperado(caso: str) -> str:
    if caso in _SIEMPRE_BLOQUEADOS:
        return "bloqueado"
    if caso == "cvv-context":
        return "bloqueado" if acciones.bloquea("sad_cvv") else "reenviado"
    return "bloqueado"


def coincide(esperado_: str, real: str) -> bool:
    """``ensayo_bloquearia`` cumple un ``bloqueado``: detecto y lo dejo pasar
    solo porque el filtro esta en ensayo."""
    return real == esperado_ or (esperado_ == "bloqueado" and real == "ensayo_bloquearia")


def obtenido(respuesta: httpx.Response) -> str:
    if respuesta.status_code == 400:
        try:
            tipo = respuesta.json().get("error", {}).get("type", "")
        except ValueError:
            tipo = ""
        if tipo.startswith("filtro_ia_"):
            return "bloqueado"
    if respuesta.status_code in (401, 404, 413, 500, 502, 503):
        # El filtro mismo no atendio: no es "reenviado", es una falla del canary.
        return f"error_{respuesta.status_code}"
    if respuesta.headers.get("x-filtro-veredicto") == "ensayo_bloquearia":
        return "ensayo_bloquearia"
    return "reenviado"


def correr(cliente: httpx.Client, token: str) -> Tuple[int, List[Dict[str, str]]]:
    fallos, filas = 0, []
    for nombre, texto in CASES:
        cuerpo = {"model": MODELO, "messages": [{"role": "user", "content": texto}]}
        try:
            respuesta = cliente.post("/v1/messages/count_tokens", json=cuerpo,
                                     headers={"x-api-key": token,
                                              "anthropic-version": "2023-06-01"})
            real = obtenido(respuesta)
        except httpx.HTTPError as error:
            real = "sin_conexion:" + type(error).__name__
        ok = coincide(esperado(nombre), real)
        fallos += 0 if ok else 1
        fila = {"caso": nombre, "esperado": esperado(nombre), "obtenido": real, "ok": ok}
        filas.append(fila)
        log.info("canary caso", extra={f"ctx_{k}": v for k, v in fila.items()} | {"ctx_evento": "canary_caso"})
    log.info("canary", extra={"ctx_evento": "canary_resumen", "ctx_canary_casos": len(CASES),
                              "ctx_canary_fallos": fallos})
    return fallos, filas


def main() -> int:
    url = os.environ.get("FILTRO_URL", "http://filtro-ia:8080")
    with open(os.environ.get("FILTRO_TOKEN_ARCHIVO", "/run/secrets/filtro_token"), encoding="utf-8") as f:
        token = f.read().strip()
    with httpx.Client(base_url=url, timeout=30.0) as cliente:
        fallos, _ = correr(cliente, token)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
