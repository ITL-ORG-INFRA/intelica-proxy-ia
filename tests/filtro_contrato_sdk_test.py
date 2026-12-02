"""T4: contrato con el SDK que usa sfb (anthropic==1.5.0, el de su uv.lock).

El SDK de verdad, por HTTP de verdad, contra el filtro en un hilo; Anthropic
sigue siendo falso. Comprueba lo que sfb necesita sin cambiar su codigo:

- ANTHROPIC_BASE_URL alcanza para apuntar sfb al filtro (connect() no pasa
  base_url y el SDK lee la variable);
- messages.stream().get_final_message() funciona con los pings del filtro;
- el thinking con su firma llega intacto;
- un 400 filtro_ia_* no se reintenta;
- un 429 llega con retry-after;
- count_tokens funciona;
- un PAN en la respuesta llega como APIStatusError con su tipo.

Necesita anthropic==1.5.0 (requirements-pruebas.txt). Corre en la etapa de
pruebas de la imagen; sin el paquete se salta y lo dice.

    .venv/bin/python tests/filtro_contrato_sdk_test.py
"""
import json
import os
import sys

from filtro_dobles import (FIRMA, TOKEN, AnthropicFalso, ck, crear_filtro, servidor_en_hilo,
                           stream_texto, terminar)

try:
    import anthropic
except ImportError:
    print("SALTADA: falta anthropic==1.5.0 (pip install -r docker/filtro-ia/requirements-pruebas.txt)")
    sys.exit(0 if os.environ.get("FILTRO_PERMITIR_SALTAR") == "1" else 1)


class Contador:
    """Cuenta cuantas peticiones HTTP recibe el filtro (para ver reintentos)."""

    def __init__(self, app):
        self.app, self.n = app, 0

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/v1/"):
            self.n += 1
        await self.app(scope, receive, send)


def params(texto="Infer fee 2CB4111."):
    return {
        "model": "claude-sonnet-5-5", "max_tokens": 1024,
        "system": [{"type": "text", "text": "You infer fees.", "cache_control": {"type": "ephemeral"}}],
        "tools": [{"name": "corpus_siblings", "description": "rows",
                   "input_schema": {"type": "object", "properties": {"family": {"type": "string"}}}}],
        "messages": [{"role": "user", "content": [{"type": "text", "text": texto}]}],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "high"},
    }


print("SDK anthropic", anthropic.__version__)
ck("es la version del lock de sfb", anthropic.__version__ == "1.5.0", anthropic.__version__)

falso = AnthropicFalso()
falso.responder(pausa=0.02)
app = Contador(crear_filtro(falso, ping_cada=0.03))
with servidor_en_hilo(app) as url:
    os.environ["ANTHROPIC_BASE_URL"] = url
    cliente = anthropic.Anthropic(api_key=TOKEN, max_retries=2)  # como connect() de sfb, sin base_url

    print("== stream con pings ==")
    with cliente.messages.stream(**params()) as stream:
        mensaje = stream.get_final_message()
        cabeceras = stream.response.headers
    tipos = [b.type for b in mensaje.content]
    ck("llega el mensaje completo (thinking + text)", tipos == ["thinking", "text"], tipos)
    ck("la firma del thinking llega intacta", mensaje.content[0].signature == FIRMA)
    ck("usage con cache", mensaje.usage.cache_read_input_tokens == 100 and mensaje.usage.output_tokens == 42)
    ck("vuelven las cabeceras de limites", cabeceras.get("anthropic-ratelimit-requests-remaining") == "49")
    enviada = falso.peticiones[-1]["cuerpo"]
    ck("el cuerpo que ve Anthropic trae stream=true y la forma de sfb",
       enviada.get("stream") is True and enviada["thinking"] == {"type": "adaptive"})

    print("\n== segundo turno con tool_use, como loop.py de sfb ==")
    falso.responder(partes=stream_texto(con_tool=True))
    with cliente.messages.stream(**params()) as stream:
        con_tool = stream.get_final_message()
    # model_client.py:113 de sfb: asi guarda y re-envia el turno de assistant
    turno = [b.to_dict(mode="json", exclude_none=True) for b in con_tool.content]
    uso = next(b for b in turno if b["type"] == "tool_use")
    ck("el SDK deja caller en el tool_use que re-envia sfb", uso.get("caller") == {"type": "direct"}, uso)
    segundo = params()
    segundo["messages"] += [
        {"role": "assistant", "content": turno},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": uso["id"], "content": "3 rows"}]},
    ]
    falso.responder()
    try:
        with cliente.messages.stream(**segundo) as stream:
            stream.get_final_message()
        ck("el segundo turno (tool_use con caller + tool_result) pasa", True)
    except anthropic.APIStatusError as error:
        ck("el segundo turno (tool_use con caller + tool_result) pasa", False, error.body)
    reenviado = falso.peticiones[-1]["cuerpo"]["messages"][1]["content"]
    ck("Anthropic recibe el tool_use con su caller intacto",
       next(b for b in reenviado if b["type"] == "tool_use").get("caller") == {"type": "direct"}, reenviado)

    print("\n== 400 del filtro ==")
    app.n = 0
    try:
        with cliente.messages.stream(**params("El numero es 4111111111111111 gracias")) as stream:
            stream.get_final_message()
        ck("un PAN en la ida levanta un error", False)
    except anthropic.BadRequestError as error:
        ck("BadRequestError con tipo filtro_ia_chd", error.body["error"]["type"] == "filtro_ia_chd", error.body)
    ck("el SDK no reintenta el 400", app.n == 1, app.n)

    print("\n== 429 ==")
    falso.responder(429, partes=[json.dumps({"type": "error", "error": {
        "type": "rate_limit_error", "message": "slow"}}).encode()],
        cabeceras={"content-type": "application/json", "retry-after": "17"})
    sin_reintentos = anthropic.Anthropic(api_key=TOKEN, max_retries=0)
    try:
        sin_reintentos.messages.create(**params(), stream=True)
        ck("un 429 levanta un error", False)
    except anthropic.RateLimitError as error:
        ck("RateLimitError con retry-after intacto", error.response.headers.get("retry-after") == "17")

    print("\n== count_tokens ==")
    p = params()
    p.pop("max_tokens")
    ck("count_tokens devuelve el conteo", cliente.messages.count_tokens(**p).input_tokens == 77)

    print("\n== PAN en la respuesta ==")
    falso.responder(partes=stream_texto(texto="Card 4111 1111 1111 1111 was used"))
    app.n = 0
    try:
        with cliente.messages.stream(**params()) as stream:
            stream.get_final_message()
        ck("un PAN en la respuesta levanta un error", False)
    except anthropic.APIStatusError as error:
        tipo = (error.body or {}).get("error", {}).get("type") if isinstance(error.body, dict) else None
        ck("APIStatusError con tipo filtro_ia_pan_en_respuesta", tipo == "filtro_ia_pan_en_respuesta", error.body)
        ck("sfb no lo toma como rate limit ni overload (no reintenta)",
           tipo not in ("rate_limit_error", "overloaded_error"))
    ck("el SDK no repite la peticion", app.n == 1, app.n)

terminar()
