"""El servidor: autenticacion, cabeceras, modos, rechazos y streaming (T3).

Sin red: Anthropic es un httpx.MockTransport (filtro_dobles.AnthropicFalso).

    .venv/bin/python tests/filtro_servidor_test.py
"""
import asyncio
import json

from filtro_dobles import (LLAVE, TOKEN, AnthropicFalso, ck, crear_filtro, cuerpo_sfb, evento,
                           pedir, stream_texto, terminar)

from filtro import sse

M = "/v1/messages"
C = "/v1/messages/count_tokens"


async def principal():
    print("== rutas y autenticacion ==")
    falso = AnthropicFalso()
    filtro = crear_filtro(falso)
    r = await pedir(filtro, "/salud", metodo="GET", cabeceras={"x-api-key": ""})
    ck("GET /salud responde 200 sin token", r.status_code == 200 and r.json()["modo"] == "aplicar")
    r = await pedir(filtro, "/v1/models", metodo="GET")
    ck("una ruta que no existe -> 404", r.status_code == 404)
    r = await pedir(filtro, M, cuerpo_sfb(), cabeceras={"x-api-key": "otra"})
    ck("token interno equivocado -> 401", r.status_code == 401 and not falso.peticiones)
    r = await pedir(filtro, M, cuerpo_sfb(), cabeceras={"anthropic-beta": "files-api-2025-04-14"})
    ck("anthropic-beta no permitida -> 400 filtro_ia_esquema",
       r.status_code == 400 and r.json()["error"]["type"] == "filtro_ia_esquema" and not falso.peticiones)
    r = await pedir(filtro, M, crudo=b"{no es json")
    ck("cuerpo que no es JSON -> 400 filtro_ia_esquema", r.status_code == 400
       and r.json()["error"]["type"] == "filtro_ia_esquema")
    chico = crear_filtro(falso, max_cuerpo=100)
    r = await pedir(chico, M, cuerpo_sfb())
    ck("cuerpo mayor al tope -> 413", r.status_code == 413)

    print("\n== rechazo en la ida ==")
    falso = AnthropicFalso()
    filtro = crear_filtro(falso)
    r = await pedir(filtro, M, cuerpo_sfb("El numero es 4111111111111111 gracias"))
    error = r.json()["error"]
    ck("PAN -> 400 filtro_ia_chd", r.status_code == 400 and error["type"] == "filtro_ia_chd", r.text)
    ck("el 400 dice capa, regla y ruta", "capa 3" in error["message"] and "regla pan" in error["message"],
       error["message"])
    ck("el 400 no lleva el valor", "4111" not in r.text)
    ck("nada llego a Anthropic", not falso.peticiones)

    print("\n== lo que se manda a Anthropic ==")
    falso = AnthropicFalso()
    filtro = crear_filtro(falso)
    r = await pedir(filtro, M, cuerpo_sfb("Ｆｅｅ ２CB4111"),
                    cabeceras={"user-agent": "Anthropic/Python 1.5.0", "x-stainless-os": "Linux",
                               "x-stainless-runtime-version": "3.12.7"})
    enviada = falso.peticiones[0]
    ck("la llave real reemplaza al token interno",
       enviada["cabeceras"].get("x-api-key") == LLAVE and TOKEN not in json.dumps(enviada["cabeceras"]))
    ck("no viajan User-Agent del SDK ni X-Stainless-*",
       "Anthropic/Python" not in enviada["cabeceras"].get("user-agent", "")
       and not any(k.startswith("x-stainless") for k in enviada["cabeceras"]))
    ck("anthropic-version viaja", enviada["cabeceras"].get("anthropic-version") == "2023-06-01")
    ck("el texto de user viaja como lo mando sfb, sin normalizar",
       enviada["cuerpo"]["messages"][0]["content"][0]["text"] == "Ｆｅｅ ２CB4111")
    ck("los bloques de assistant viajan iguales",
       enviada["cuerpo"]["messages"][1] == cuerpo_sfb()["messages"][1])

    print("\n== se reenvia el cuerpo original ==")
    falso = AnthropicFalso()
    filtro = crear_filtro(falso)
    raro = cuerpo_sfb("Fee\u200b ２CB4111 a ０.５０ USD, tramo 1\u20112")
    raro["messages"][2]["content"][0]["content"] = "3 rows:\u00a0USD ０.０１５０"
    r2 = await pedir(filtro, M, raro)
    ck("la peticion con U+200B, ancho completo y U+2011 pasa", r2.status_code == 200, r2.status_code)
    ck("llega a Anthropic el mismo contenido que mando sfb, byte a byte",
       falso.peticiones[0]["crudo"] == json.dumps(raro, ensure_ascii=False, separators=(",", ":")).encode())

    print("\n== clave duplicada: viaja el valor que se escaneo ==")
    pan_primero = (b'{"model": "claude-sonnet-5-5", "messages": [{"role": "user", '
                   b'"content": [{"type": "text", "text": "Pago 4111111111111111", "text": "Hola"}]}]}')
    falso = AnthropicFalso()
    falso.responder(200, partes=[b'{"input_tokens": 3}'], cabeceras={"content-type": "application/json"})
    r2 = await pedir(crear_filtro(falso), C, crudo=pan_primero)
    ck("con la clave repetida, se escanea el ultimo valor y pasa", r2.status_code == 200, r2.status_code)
    ck("y viaja solo ese valor: el PAN del primero no llega a Anthropic",
       b"4111" not in falso.peticiones[0]["crudo"] and b'"text":"Hola"' in falso.peticiones[0]["crudo"],
       falso.peticiones[0]["crudo"])
    pan_ultimo = pan_primero.replace(b'"text": "Pago 4111111111111111", "text": "Hola"',
                                     b'"text": "Hola", "text": "Pago 4111111111111111"')
    falso = AnthropicFalso()
    r2 = await pedir(crear_filtro(falso), C, crudo=pan_ultimo)
    ck("si el PAN es el ultimo valor, bloquea y nada llega a Anthropic",
       r2.status_code == 400 and r2.json()["error"]["type"] == "filtro_ia_chd" and not falso.peticiones, r2.text)

    print("\n== streaming ==")
    ck("respuesta 200 en stream", r.status_code == 200, r.status_code)
    original = b"".join(stream_texto())
    ck("los eventos liberados son los originales, byte a byte", r.content.endswith(original))
    ck("vuelven las cabeceras de limites y request-id",
       r.headers.get("anthropic-ratelimit-requests-remaining") == "49"
       and r.headers.get("request-id") == "req_falso_1")
    ck("no vuelven otras cabeceras de Anthropic", "anthropic-organization-id" not in r.headers)

    falso = AnthropicFalso()
    falso.responder(pausa=0.03)
    filtro = crear_filtro(falso, ping_cada=0.05)
    r = await pedir(filtro, M, cuerpo_sfb())
    previo = r.content[: len(r.content) - len(b"".join(stream_texto()))]
    ck("mientras acumula manda pings", previo.count(sse.PING) >= 2, previo[:200])
    ck("y despues el stream entero", r.content.endswith(b"".join(stream_texto())))

    falso = AnthropicFalso()
    falso.responder(partes=stream_texto(texto="Your card 4111 1111 1111 1111 was used"))
    filtro = crear_filtro(falso)
    r = await pedir(filtro, M, cuerpo_sfb())
    eventos = sse.separar_eventos(r.content)
    ck("PAN en un text_delta -> un unico event: error", [e[0] for e in eventos] == ["error"], eventos[:3])
    datos = json.loads(eventos[0][1]) if eventos else {}
    ck("con tipo filtro_ia_pan_en_respuesta", datos.get("error", {}).get("type") == "filtro_ia_pan_en_respuesta")
    ck("y sin el valor", "4111" not in r.text)

    falso = AnthropicFalso()
    falso.responder(partes=stream_texto(thinking="PIN-based debit: USD 0.0150", con_tool=True))
    filtro = crear_filtro(falso)
    r = await pedir(filtro, M, cuerpo_sfb())
    ck("un sad_pin en el thinking de la respuesta se registra y la respuesta sale",
       r.content.endswith(b"".join(stream_texto(thinking="PIN-based debit: USD 0.0150", con_tool=True))))

    sobrecarga = stream_texto()[:3] + [evento("error", {"type": "error", "error": {
        "type": "overloaded_error", "message": "Overloaded"}})]
    falso = AnthropicFalso()
    falso.responder(partes=sobrecarga)
    filtro = crear_filtro(falso)
    r = await pedir(filtro, M, cuerpo_sfb())
    ck("overloaded_error a mitad del stream se reenvia tal cual", r.content.endswith(b"".join(sobrecarga)))

    print("\n== errores de Anthropic ==")
    falso = AnthropicFalso()
    falso.responder(429, partes=[json.dumps({"type": "error", "error": {
        "type": "rate_limit_error", "message": "slow down"}}).encode()],
        cabeceras={"content-type": "application/json", "retry-after": "17",
                   "anthropic-ratelimit-requests-remaining": "0"})
    filtro = crear_filtro(falso)
    r = await pedir(filtro, M, cuerpo_sfb())
    ck("429 se reenvia con su estado", r.status_code == 429)
    ck("con retry-after intacto", r.headers.get("retry-after") == "17")
    ck("y con su tipo de error", r.json()["error"]["type"] == "rate_limit_error")

    falso = AnthropicFalso()
    falso.responder(400, partes=[json.dumps({"type": "error", "error": {
        "type": "invalid_request_error", "message": "bad value 4111111111111111"}}).encode()],
        cabeceras={"content-type": "application/json"})
    filtro = crear_filtro(falso)
    r = await pedir(filtro, M, cuerpo_sfb())
    ck("un error de Anthropic que cita un PAN conserva estado y tipo, sin el texto",
       r.status_code == 400 and r.json()["error"]["type"] == "invalid_request_error" and "4111" not in r.text,
       r.text)

    print("\n== modo ensayo ==")
    falso = AnthropicFalso()
    filtro = crear_filtro(falso, modo="ensayo")
    r = await pedir(filtro, M, cuerpo_sfb())
    ck("ensayo: /v1/messages -> 503 y nada sale", r.status_code == 503 and not falso.peticiones)
    conteo = cuerpo_sfb("El numero es 4111111111111111 gracias", stream=False)
    del conteo["max_tokens"]
    r = await pedir(filtro, C, conteo)
    ck("ensayo: count_tokens con hallazgo se reenvia igual y devuelve el conteo",
       r.status_code == 200 and r.json() == {"input_tokens": 77}, r.text)
    ck("ensayo: lo que se habria bloqueado vuelve con x-filtro-veredicto: ensayo_bloquearia",
       r.headers.get("x-filtro-veredicto") == "ensayo_bloquearia", dict(r.headers))
    limpio_ensayo = cuerpo_sfb(stream=False)
    del limpio_ensayo["max_tokens"]
    r = await pedir(filtro, C, limpio_ensayo)
    ck("ensayo: una peticion limpia no lleva la cabecera",
       r.status_code == 200 and "x-filtro-veredicto" not in r.headers, dict(r.headers))

    print("\n== count_tokens en modo aplicar ==")
    falso = AnthropicFalso()
    filtro = crear_filtro(falso)
    limpio = cuerpo_sfb(stream=False)
    del limpio["max_tokens"]
    r = await pedir(filtro, C, limpio)
    ck("count_tokens limpio devuelve el conteo", r.status_code == 200 and r.json()["input_tokens"] == 77)


asyncio.run(principal())
terminar()
