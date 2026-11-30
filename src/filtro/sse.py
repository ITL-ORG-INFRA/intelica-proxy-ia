"""Server-sent events de la Messages API: acumular, reconstruir y emitir.

El filtro no libera ni un evento de la respuesta hasta tener el stream
completo y escaneado. Mientras espera manda ``event: ping`` (el SDK los
ignora, Anthropic tambien los manda). Con el stream completo:

- limpio -> se liberan los bytes originales, tal cual llegaron;
- con algo que bloquea -> un unico ``event: error``.

Como el 200 ya salio, un error a esas alturas solo puede viajar como evento.
El SDK lo convierte en APIStatusError y sfb no lo reintenta: su tipo no es
rate_limit_error ni overloaded_error.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

PING = b'event: ping\ndata: {"type": "ping"}\n\n'


def evento_error(tipo: str, mensaje: str) -> bytes:
    datos = json.dumps({"type": "error", "error": {"type": tipo, "message": mensaje}},
                       ensure_ascii=False)
    return f"event: error\ndata: {datos}\n\n".encode("utf-8")


def cuerpo_error(tipo: str, mensaje: str) -> bytes:
    return json.dumps({"type": "error", "error": {"type": tipo, "message": mensaje}},
                      ensure_ascii=False).encode("utf-8")


def separar_eventos(crudo: bytes) -> List[Tuple[str, str]]:
    """Parte el stream en (evento, data). Tolera CRLF y lineas data multiples."""
    texto = crudo.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    eventos: List[Tuple[str, str]] = []
    for bloque in texto.split("\n\n"):
        if not bloque.strip():
            continue
        nombre, datos = "message", []
        for linea in bloque.split("\n"):
            if linea.startswith(":"):
                continue
            campo, _, valor = linea.partition(":")
            if valor.startswith(" "):
                valor = valor[1:]
            if campo == "event":
                nombre = valor
            elif campo == "data":
                datos.append(valor)
        eventos.append((nombre, "\n".join(datos)))
    return eventos


@dataclass
class Reconstruido:
    """Lo que el modelo devolvio, armado a partir de los eventos."""
    bloques: List[Dict[str, Any]] = field(default_factory=list)
    usage: Dict[str, Any] = field(default_factory=dict)
    error: Optional[Dict[str, Any]] = None
    stop_reason: Optional[str] = None
    json_invalido: List[int] = field(default_factory=list)


def reconstruir(eventos: List[Tuple[str, str]]) -> Reconstruido:
    """Arma los bloques de contenido a partir de los deltas."""
    salida = Reconstruido()
    por_indice: Dict[int, Dict[str, Any]] = {}
    json_parcial: Dict[int, List[str]] = {}

    for nombre, datos in eventos:
        if nombre == "ping" or not datos:
            continue
        try:
            dato = json.loads(datos)
        except json.JSONDecodeError:
            continue
        if not isinstance(dato, dict):
            continue
        tipo = dato.get("type", nombre)

        if tipo == "message_start":
            mensaje = dato.get("message") or {}
            salida.usage.update(mensaje.get("usage") or {})
        elif tipo == "content_block_start":
            indice = dato.get("index", len(por_indice))
            bloque = dict(dato.get("content_block") or {})
            if bloque.get("type") == "tool_use":
                bloque.setdefault("input", {})
                json_parcial[indice] = []
            por_indice[indice] = bloque
        elif tipo == "content_block_delta":
            indice = dato.get("index", 0)
            bloque = por_indice.setdefault(indice, {"type": "text", "text": ""})
            delta = dato.get("delta") or {}
            dtipo = delta.get("type")
            if dtipo == "text_delta":
                bloque["text"] = bloque.get("text", "") + delta.get("text", "")
            elif dtipo == "thinking_delta":
                bloque["thinking"] = bloque.get("thinking", "") + delta.get("thinking", "")
            elif dtipo == "signature_delta":
                bloque["signature"] = bloque.get("signature", "") + delta.get("signature", "")
            elif dtipo == "input_json_delta":
                json_parcial.setdefault(indice, []).append(delta.get("partial_json", ""))
            elif dtipo == "citations_delta":
                bloque.setdefault("citations", []).append(delta.get("citation"))
            else:
                # Un delta desconocido se guarda entero: se escanea igual.
                bloque.setdefault("_otros", []).append(delta)
        elif tipo == "message_delta":
            salida.usage.update(dato.get("usage") or {})
            salida.stop_reason = (dato.get("delta") or {}).get("stop_reason", salida.stop_reason)
        elif tipo == "error":
            salida.error = dato.get("error") or {}

    for indice, partes in json_parcial.items():
        texto = "".join(partes)
        if not texto:
            continue
        try:
            por_indice[indice]["input"] = json.loads(texto)
        except json.JSONDecodeError:
            # Un JSON a medias (stream cortado) se escanea como texto.
            por_indice[indice]["input"] = {"_json_crudo": texto}
            salida.json_invalido.append(indice)

    salida.bloques = [por_indice[i] for i in sorted(por_indice)]
    return salida
