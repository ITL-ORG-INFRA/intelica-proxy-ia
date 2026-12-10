"""T1 y T2: la politica sincrona y la integridad de lo que se reenvia.

    .venv/bin/python tests/filtro_politica_test.py
"""
import base64
import copy
import json

from filtro_dobles import FIRMA, ck, cuerpo_sfb, terminar

from filtro import acciones, escaneo


def reglas(resultado):
    return sorted({h.regla for h in resultado.hallazgos})


def bloqueantes(resultado):
    return sorted({h.regla for h in resultado.bloqueantes})


print("== T1: formas reales de sfb ==")
r = escaneo.escanear_peticion(cuerpo_sfb())
ck("la peticion real de sfb (system, tools, thinking, tool_use, tool_result) pasa limpia",
   r.hallazgos == [], [h.como_dict() for h in r.hallazgos])

r = escaneo.escanear_peticion({"model": "claude-sonnet-5-5", "messages": [
    {"role": "user", "content": "hola"}]})
ck("content como texto plano pasa", not r.hallazgos, reglas(r))

conteo = cuerpo_sfb(stream=False)
del conteo["max_tokens"]
ck("la forma de count_tokens (sin max_tokens) pasa", not escaneo.escanear_peticion(conteo).hallazgos)

redactado = cuerpo_sfb()
redactado["messages"][1]["content"].insert(0, {"type": "redacted_thinking", "data": FIRMA * 3})
ck("redacted_thinking en assistant pasa (D10)", not escaneo.escanear_peticion(redactado).bloquea,
   reglas(escaneo.escanear_peticion(redactado)))

print("\n== T1: lo que se rechaza ==")
c = cuerpo_sfb(metadata={"user_id": "x"})
ck("clave desconocida -> vl.schema.unknown_key", "vl.schema.unknown_key" in bloqueantes(escaneo.escanear_peticion(c)))

c = cuerpo_sfb()
c["messages"][0]["content"].append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                                 "data": "iVBORw0KGgo="}})
r = escaneo.escanear_peticion(c)
ck("bloque image -> esquema.bloque", "esquema.bloque" in bloqueantes(r), reglas(r))

c = cuerpo_sfb()
c["messages"][2]["content"][0]["content"] = [{"type": "text", "text": "rows"}]
r = escaneo.escanear_peticion(c)
ck("tool_result.content como lista -> bloquea", r.bloquea and "esquema.bloque" in reglas(r), reglas(r))

c = cuerpo_sfb()
c["messages"][0]["content"].append({"type": "thinking", "thinking": "x", "signature": "y"})
ck("thinking en un mensaje de user -> esquema.bloque", "esquema.bloque" in bloqueantes(escaneo.escanear_peticion(c)))

uso = cuerpo_sfb()["messages"][1]["content"][2]
ck("el tool_use de la forma real de sfb trae caller direct", uso.get("caller") == {"type": "direct"}, uso)

c = cuerpo_sfb()
c["messages"][1]["content"][2]["caller"] = {"type": "code_execution_20260120", "tool_id": "srvtoolu_1"}
r = escaneo.escanear_peticion(c)
ck("caller de un server tool (con tool_id) -> bloquea", r.bloquea and
   {"vl.schema.unknown_key", "esquema.valor"} & set(bloqueantes(r)), reglas(r))

c = cuerpo_sfb()
c["messages"][1]["content"][2]["caller"] = {"type": "code_execution_20250825"}
r = escaneo.escanear_peticion(c)
ck("caller con otro type -> esquema.valor", "esquema.valor" in bloqueantes(r), reglas(r))

c = cuerpo_sfb()
c["messages"][1]["content"][2]["caller"] = "direct"
r = escaneo.escanear_peticion(c)
ck("caller como texto -> esquema.valor", "esquema.valor" in bloqueantes(r), reglas(r))

c = cuerpo_sfb()
c["messages"][0]["content"][0]["caller"] = {"type": "direct"}
r = escaneo.escanear_peticion(c)
ck("caller fuera de un tool_use -> esquema.valor", "esquema.valor" in bloqueantes(r), reglas(r))

c = cuerpo_sfb()
c["messages"].append({"role": "system", "content": "x"})
ck("rol desconocido -> esquema.rol", "esquema.rol" in bloqueantes(escaneo.escanear_peticion(c)))

c = cuerpo_sfb(output_config={"effort": "infinito"})
ck("effort fuera de la lista -> esquema.valor", "esquema.valor" in bloqueantes(escaneo.escanear_peticion(c)))

c = cuerpo_sfb()
c["tools"][0]["input_schema"]["properties"]["card_number"] = {"type": "string"}
r = escaneo.escanear_peticion(c)
ck("campo sensible dentro de input_schema -> capa 2", {"vl.field_name", "campo"} & set(bloqueantes(r)), reglas(r))

print("\n== T1: contenido ==")
c = cuerpo_sfb("El numero es 4111111111111111 gracias")
r = escaneo.escanear_peticion(c)
ck("PAN en el texto de user -> bloquea con filtro_ia_chd", r.bloquea and r.tipo_error() == "filtro_ia_chd", reglas(r))
ck("el mensaje del 400 no lleva el PAN", "4111" not in r.mensaje(), r.mensaje())

c = cuerpo_sfb()
c["messages"][1]["content"][2]["input"]["limit"] = 4111111111111111
r = escaneo.escanear_peticion(c)
ck("PAN como entero en tool_use.input -> bloquea", "pan" in bloqueantes(r), reglas(r))

c = cuerpo_sfb()
c["messages"][2]["content"][0]["content"] = "banda ;4111111111111111=25121011000000000?"
ck("track 2 en un tool_result -> bloquea", "sad_track" in bloqueantes(escaneo.escanear_peticion(c)))

c = cuerpo_sfb("Pago con ４１１１１１１１１１１１１１１１")
ck("PAN en ancho completo -> bloquea", "pan" in bloqueantes(escaneo.escanear_peticion(c)))

c = cuerpo_sfb()
c["messages"][1]["content"][1]["text"] = "Numero 4111​1111​1111​1111"
ck("PAN con ancho cero en un texto de assistant -> bloquea", "pan" in bloqueantes(escaneo.escanear_peticion(c)))

pdf = base64.b64encode(b"%PDF-1.7\n" + b"x" * 64).decode()
c = cuerpo_sfb(f"adjunto {pdf}")
ck("PDF en base64 en el texto -> capa 5 bloquea", "binary" in bloqueantes(escaneo.escanear_peticion(c)))

png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64).decode()
c = cuerpo_sfb()
c["messages"][1]["content"][0]["signature"] = png
ck("una signature con cabecera PNG no dispara la capa 5 (es opaca)",
   "binary" not in reglas(escaneo.escanear_peticion(c)))

c = cuerpo_sfb()
c["messages"][1]["content"][0]["signature"] = "abc4111111111111111xyz"
ck("pero un PAN dentro de la signature si bloquea (capas 3 y 4)",
   "pan" in bloqueantes(escaneo.escanear_peticion(c)))

print("\n== D2: CVV y PIN en contexto se registran ==")
for frase, regla in (("PIN-based debit transactions: USD 0.0150", "sad_pin"),
                     ("CVC 2 Validation Service fee 0.0025", "sad_cvv")):
    r = escaneo.escanear_peticion(cuerpo_sfb(frase))
    ck(f"'{frase}' -> {regla} registrado, no bloquea", regla in reglas(r) and not r.bloquea, reglas(r))

print("\n== D-1 y D-2..D-7 ==")
r = escaneo.escanear_peticion(cuerpo_sfb("Driver={ODBC Driver 18};Server=x;Uid=sfb;Pwd=SuperSecreta1;"))
ck("una cadena de conexion con Pwd= -> bloquea con filtro_ia_secreto",
   r.bloquea and r.tipo_error() == "filtro_ia_secreto", reglas(r))
r = escaneo.escanear_peticion(cuerpo_sfb("Contact pricing@bank.example for details"))
ck("un correo se registra y no bloquea", "dp.correo" in reglas(r) and not r.bloquea, reglas(r))

print("\n== detection2 es solo metrica (D3) ==")
ck("d2.pan registra", acciones.accion("d2.pan")[0] == acciones.REGISTRAR)
ck("una regla desconocida bloquea (falla cerrado)", acciones.bloquea("regla-que-no-existe"))

print("\n== T2: integridad de lo que se reenvia ==")
# U+200B (zero width), digitos de ancho completo, U+2011 (guion que no corta) y ™:
# todo lo que la normalizacion cambiaria.
raro = "Ｆｅｅ\u200b ２CB4111 cuesta ０.５０ USD, rango 1\u20112 ™"
original = cuerpo_sfb(raro, system=[{"type": "text", "text": "Sistema\u00a0con\u2011guion ０"}])
original["messages"][2]["content"][0]["content"] = "resultado\u200b ０.５０"
antes = copy.deepcopy(original)
r = escaneo.escanear_peticion(original)
enviar = r.enviar
ck("una peticion limpia con caracteres raros pasa", not r.bloquea, reglas(r))
ck("el cuerpo recibido no se modifica en el lugar", original == antes)
ck("se reenvia el cuerpo original, sin normalizar", enviar == antes)
ck("el texto de user viaja tal cual (zero width, ancho completo, U+2011)",
   enviar["messages"][0]["content"][0]["text"] == raro, enviar["messages"][0]["content"][0]["text"])
ck("system y tool_result tambien viajan tal cual",
   enviar["system"][0]["text"] == "Sistema\u00a0con\u2011guion ０"
   and enviar["messages"][2]["content"][0]["content"] == "resultado\u200b ０.５０")
ck("serializado, el contenido es identico al original",
   json.dumps(enviar, ensure_ascii=False) == json.dumps(antes, ensure_ascii=False))
ck("escanear dos veces da lo mismo (el cache de prompt sigue acertando)",
   escaneo.escanear_peticion(enviar).enviar == enviar)

print("\n== se escanean la forma normalizada y la original ==")
r = escaneo.escanear_peticion(cuerpo_sfb("Pago con ４１１１\u200b１１１１\u200b1111\u200b1111 hoy"))
ck("un PAN con ancho completo y zero width sigue bloqueando por pan",
   r.bloquea and "pan" in reglas(r) and r.tipo_error() == "filtro_ia_chd", reglas(r))
r = escaneo.escanear_peticion(cuerpo_sfb("Pago con ４１１１１１１１１１１１１１１１ hoy"))
ck("un PAN todo en ancho completo bloquea", r.bloquea and "pan" in reglas(r), reglas(r))
ck("la forma original tambien se escanea (sin normalizar, el regex ve el PAN contiguo)",
   any(h.regla == "pan" for h in escaneo.escanear_texto("Pago 4111111111111111", "$", normalizar=False)))
ck("cada hallazgo cuenta una vez aunque lo vean las dos formas",
   len([h for h in escaneo.escanear_peticion(cuerpo_sfb("Pago 4111111111111111")).hallazgos
        if h.regla == "pan"]) == 1)

terminar()
