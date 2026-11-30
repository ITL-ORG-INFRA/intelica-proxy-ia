#!/usr/bin/env python3
"""Ensayo de falsos positivos del filtro, sin red (T6-c del plan).

Pasa por el mismo escaneo que el filtro una o varias peticiones y cuenta
hallazgos por regla. Nunca imprime un valor: solo regla, accion y cuantas
veces. Lo corre Diego sobre un export de sfb; no habla con AWS ni con
Anthropic.

Entradas que acepta (archivo .json o .jsonl):
- un cuerpo de peticion de la Messages API, o una lista de cuerpos;
- una linea por cuerpo (.jsonl);
- un export de ``inference_call.transcript``: una lista de mensajes
  (``[{"role": ..., "content": ...}, ...]``) o una lista de esas listas. Se
  envuelve como ``{"model": "ensayo", "messages": <transcript>}``.

    python3 scripts/ensayo_filtro.py export.json [otro.jsonl ...]

Sale con 1 si alguna regla que bloquea aparece: es el criterio de T6.
"""
from __future__ import annotations

import collections
import json
import os
import sys
from typing import Any, Iterator

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from filtro import escaneo  # noqa: E402


def _cuerpos(objeto: Any) -> Iterator[dict]:
    if isinstance(objeto, dict):
        if "messages" in objeto:
            yield objeto
        elif "params" in objeto and isinstance(objeto["params"], dict):
            yield objeto["params"]
        return
    if isinstance(objeto, list) and objeto:
        if all(isinstance(m, dict) and "role" in m for m in objeto):
            yield {"model": "ensayo", "messages": objeto}
            return
        for elemento in objeto:
            yield from _cuerpos(elemento)


def leer(ruta: str) -> Iterator[dict]:
    with open(ruta, encoding="utf-8") as archivo:
        if ruta.endswith(".jsonl"):
            for linea in archivo:
                if linea.strip():
                    yield from _cuerpos(json.loads(linea))
        else:
            yield from _cuerpos(json.load(archivo))


def main(rutas: list) -> int:
    if not rutas:
        print(__doc__)
        return 2
    conteo: collections.Counter = collections.Counter()
    peticiones = bloqueadas = 0
    for ruta in rutas:
        for cuerpo in leer(ruta):
            peticiones += 1
            resultado = escaneo.escanear_peticion(cuerpo)
            bloqueadas += 1 if resultado.bloquea else 0
            for hallazgo in resultado.hallazgos:
                conteo[(hallazgo.accion, hallazgo.regla)] += 1
    print(f"peticiones: {peticiones} · bloqueadas: {bloqueadas}")
    print(f"{'accion':<10} {'regla':<28} veces")
    for (accion, regla), veces in sorted(conteo.items()):
        print(f"{accion:<10} {regla:<28} {veces}")
    return 1 if bloqueadas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
