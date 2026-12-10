"""Forma de la peticion: que bloque puede llevar cada rol, la forma
normalizada que se escanea y que textos hay que escanear.

Tres reglas gobiernan el modulo:

1. **Se escanean la forma normalizada y la original; se envia la original.**
   Todo texto que escribe sfb (system, tools, mensajes de ``user`` y
   ``tool_result``) se escanea normalizado, igual que en el proxy por lotes, y
   tambien tal cual llego. Si la peticion pasa, viaja a Anthropic sin
   normalizar: el mismo dict que se escaneo, vuelto a serializar.
2. **Lo que escribio Anthropic vuelve sin tocar.** Los bloques de ``assistant``
   (``thinking`` + ``signature``, ``text``, ``tool_use``, ``redacted_thinking``)
   no se normalizan nunca, porque cambiarlos invalida la firma del thinking.
3. **Lo opaco solo pasa por las capas 3 y 4.** ``signature`` y
   ``redacted_thinking.data`` son base64 de Anthropic: la capa 5 los marcaria
   siempre como binario, y detection2 encontraria "PANes" en sus digitos.
"""
from __future__ import annotations

import copy
from typing import Any, Iterator, List, Optional, Tuple

from normalize import normalize

from filtro.politica_sincrona import (
    BLOQUES_POR_ROL,
    BLOQUES_SYSTEM,
    CACHE_TIPOS,
    CACHE_TTL,
    CALLER_TIPOS,
    EFFORTS,
    THINKING_TIPOS,
)

#: campos que son identificadores o tipos cerrados: no se normalizan (ya los
#: valida la estructura) y normalizarlos podria romper la correspondencia
#: tool_use.id <-> tool_result.tool_use_id
_IDENTIFICADORES = frozenset({"type", "role", "model", "id", "tool_use_id", "name", "ttl"})


#: (regla, ruta) de un problema de estructura
Problema = Tuple[str, str]


def _caller_ok(valor: Any) -> bool:
    """``tool_use.caller`` exactamente ``{"type": "direct"}``: ni otro tipo ni claves de mas."""
    return isinstance(valor, dict) and set(valor) == {"type"} and valor["type"] in CALLER_TIPOS


def _cache_ok(valor: Any) -> bool:
    if not isinstance(valor, dict):
        return False
    if valor.get("type") not in CACHE_TIPOS:
        return False
    return "ttl" not in valor or valor["ttl"] in CACHE_TTL


def revisar_estructura(cuerpo: Any) -> List[Problema]:
    """Lo que la allowlist de rutas no puede ver: tipos de bloque por rol y
    valores de los campos cerrados. Devuelve (regla, ruta)."""
    if not isinstance(cuerpo, dict):
        return [("esquema.valor", "$")]
    problemas: List[Problema] = []

    if not isinstance(cuerpo.get("model"), str) or not cuerpo.get("model"):
        problemas.append(("esquema.valor", "model"))
    if "max_tokens" in cuerpo and (not isinstance(cuerpo["max_tokens"], int)
                                   or isinstance(cuerpo["max_tokens"], bool)):
        problemas.append(("esquema.valor", "max_tokens"))
    if "stream" in cuerpo and not isinstance(cuerpo["stream"], bool):
        problemas.append(("esquema.valor", "stream"))

    thinking = cuerpo.get("thinking")
    if thinking is not None and (not isinstance(thinking, dict)
                                 or thinking.get("type") not in THINKING_TIPOS):
        problemas.append(("esquema.valor", "thinking.type"))

    output_config = cuerpo.get("output_config")
    if output_config is not None:
        if not isinstance(output_config, dict) or (
                "effort" in output_config and output_config["effort"] not in EFFORTS):
            problemas.append(("esquema.valor", "output_config.effort"))

    system = cuerpo.get("system")
    if isinstance(system, list):
        for i, bloque in enumerate(system):
            ruta = f"system[{i}]"
            if not isinstance(bloque, dict) or bloque.get("type") not in BLOQUES_SYSTEM:
                problemas.append(("esquema.bloque", ruta))
            elif not isinstance(bloque.get("text"), str):
                problemas.append(("esquema.valor", ruta + ".text"))
            elif "cache_control" in bloque and not _cache_ok(bloque["cache_control"]):
                problemas.append(("esquema.valor", ruta + ".cache_control"))
    elif system is not None and not isinstance(system, str):
        problemas.append(("esquema.valor", "system"))

    tools = cuerpo.get("tools")
    if tools is not None:
        if not isinstance(tools, list):
            problemas.append(("esquema.valor", "tools"))
        else:
            for i, tool in enumerate(tools):
                if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) \
                        or not isinstance(tool.get("input_schema"), dict):
                    problemas.append(("esquema.valor", f"tools[{i}]"))
                elif "cache_control" in tool and not _cache_ok(tool["cache_control"]):
                    problemas.append(("esquema.valor", f"tools[{i}].cache_control"))

    mensajes = cuerpo.get("messages")
    if not isinstance(mensajes, list) or not mensajes:
        problemas.append(("esquema.valor", "messages"))
        return problemas

    for i, mensaje in enumerate(mensajes):
        ruta = f"messages[{i}]"
        if not isinstance(mensaje, dict):
            problemas.append(("esquema.valor", ruta))
            continue
        rol = mensaje.get("role")
        if rol not in BLOQUES_POR_ROL:
            problemas.append(("esquema.rol", ruta + ".role"))
            continue
        contenido = mensaje.get("content")
        if isinstance(contenido, str):
            continue
        if not isinstance(contenido, list):
            problemas.append(("esquema.valor", ruta + ".content"))
            continue
        for j, bloque in enumerate(contenido):
            ruta_b = f"{ruta}.content[{j}]"
            tipo = bloque.get("type") if isinstance(bloque, dict) else None
            if tipo not in BLOQUES_POR_ROL[rol]:
                problemas.append(("esquema.bloque", ruta_b))
                continue
            problemas.extend(_revisar_bloque(bloque, tipo, ruta_b))
    return problemas


def _revisar_bloque(bloque: dict, tipo: str, ruta: str) -> List[Problema]:
    esperado = {
        "text": ("text",),
        "thinking": ("thinking", "signature"),
        "redacted_thinking": ("data",),
        "tool_use": ("id", "name"),
        "tool_result": ("tool_use_id",),
    }[tipo]
    problemas = [("esquema.valor", f"{ruta}.{campo}")
                 for campo in esperado if not isinstance(bloque.get(campo), str)]
    if tipo == "tool_use" and not isinstance(bloque.get("input"), dict):
        problemas.append(("esquema.valor", f"{ruta}.input"))
    if "caller" in bloque and not (tipo == "tool_use" and _caller_ok(bloque["caller"])):
        problemas.append(("esquema.valor", f"{ruta}.caller"))
    if tipo == "tool_result":
        # sfb manda el resultado como texto. Una lista podria traer imagenes.
        if "content" in bloque and not isinstance(bloque["content"], str):
            problemas.append(("esquema.bloque", f"{ruta}.content"))
        if "is_error" in bloque and not isinstance(bloque["is_error"], bool):
            problemas.append(("esquema.valor", f"{ruta}.is_error"))
    if "cache_control" in bloque and not _cache_ok(bloque["cache_control"]):
        problemas.append(("esquema.valor", f"{ruta}.cache_control"))
    return problemas


# ---------------------------------------------------------------------------
# Normalizacion de lo que se escanea
# ---------------------------------------------------------------------------

def _normalizar_valores(nodo: Any, clave: Optional[str] = None) -> Any:
    """Normaliza las cadenas (nunca las claves) salvo los identificadores."""
    if isinstance(nodo, str):
        return nodo if clave in _IDENTIFICADORES else normalize(nodo)
    if isinstance(nodo, dict):
        return {k: _normalizar_valores(v, k) for k, v in nodo.items()}
    if isinstance(nodo, list):
        return [_normalizar_valores(v, clave) for v in nodo]
    return nodo


def normalizar_para_escaneo(cuerpo: dict) -> dict:
    """Copia del cuerpo con lo que escribio sfb normalizado y lo de
    ``assistant`` intacto. Es una de las dos formas que se escanean; la que
    viaja a Anthropic es el cuerpo original."""
    enviar = copy.deepcopy(cuerpo)
    for campo in ("system", "tools"):
        if campo in enviar:
            enviar[campo] = _normalizar_valores(enviar[campo])
    mensajes = enviar.get("messages")
    if isinstance(mensajes, list):
        for i, mensaje in enumerate(mensajes):
            if isinstance(mensaje, dict) and mensaje.get("role") == "user":
                mensajes[i] = {k: (_normalizar_valores(v, "content") if k == "content" else v)
                               for k, v in mensaje.items()}
    return enviar


# ---------------------------------------------------------------------------
# Que se escanea
# ---------------------------------------------------------------------------

def _es_opaco(clave: Optional[str], padre: Any) -> bool:
    if not isinstance(padre, dict):
        return False
    tipo = padre.get("type")
    return (clave == "signature" and tipo == "thinking") or \
           (clave == "data" and tipo == "redacted_thinking")


def textos(nodo: Any, ruta: str = "$", clave: Optional[str] = None,
           padre: Any = None) -> Iterator[Tuple[str, str, bool]]:
    """Cada valor escaneable: (ruta, texto, opaco).

    Los numeros tambien: un PAN como entero en un ``tool_use.input`` no es una
    cadena y validate_line no lo ve.
    """
    if isinstance(nodo, str):
        yield ruta, nodo, _es_opaco(clave, padre)
    elif isinstance(nodo, bool) or nodo is None:
        return
    elif isinstance(nodo, (int, float)):
        yield ruta, repr(nodo) if isinstance(nodo, float) else str(nodo), False
    elif isinstance(nodo, dict):
        for k, v in nodo.items():
            yield from textos(v, f"{ruta}.{k}", str(k), nodo)
    elif isinstance(nodo, list):
        for i, v in enumerate(nodo):
            yield from textos(v, f"{ruta}[{i}]", clave, None)


def claves(nodo: Any, ruta: str = "$") -> Iterator[Tuple[str, str]]:
    """Cada clave de cada objeto: (ruta, clave). Para la capa 2 y para que una
    clave con forma de PAN tambien se escanee."""
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            yield f"{ruta}.{k}", str(k)
            yield from claves(v, f"{ruta}.{k}")
    elif isinstance(nodo, list):
        for i, v in enumerate(nodo):
            yield from claves(v, f"{ruta}[{i}]")
