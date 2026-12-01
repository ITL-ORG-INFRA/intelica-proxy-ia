"""El canary del filtro (P12) contra un filtro de verdad en un hilo.

    .venv/bin/python tests/filtro_canary_test.py
"""
import logging

import httpx
from cases import CASES
from filtro_dobles import TOKEN, AnthropicFalso, ck, crear_filtro, servidor_en_hilo, terminar

from filtro import acciones, canary, escaneo

print("== veredicto esperado ==")
ck("los 6 casos de PAN y banda esperan 'bloqueado' sin consultar el escaneo",
   all(canary.esperado(c) == "bloqueado" for c in canary._SIEMPRE_BLOQUEADOS))
esperado_cvv = "bloqueado" if acciones.bloquea("sad_cvv") else "reenviado"
ck(f"cvv-context sigue a acciones.py (D2): {esperado_cvv}", canary.esperado("cvv-context") == esperado_cvv)

print("\n== corrida contra el filtro ==")
falso = AnthropicFalso()
with servidor_en_hilo(crear_filtro(falso)) as url:
    with httpx.Client(base_url=url, timeout=10) as cliente:
        fallos, filas = canary.correr(cliente, TOKEN)
ck("0 fallos con el filtro sano", fallos == 0, filas)
ck("solo lo que se esperaba reenviar llego a Anthropic",
   len(falso.peticiones) == sum(1 for f in filas if f["esperado"] == "reenviado"), len(falso.peticiones))
ck("ningun PAN de prueba llego a Anthropic",
   not any(b"4111" in p["crudo"] or b"5555" in p["crudo"] for p in falso.peticiones))

print("\n== en ensayo: detecta, reenvia y el canary no suena ==")
falso = AnthropicFalso()
with servidor_en_hilo(crear_filtro(falso, modo="ensayo")) as url:
    with httpx.Client(base_url=url, timeout=10) as cliente:
        fallos, filas = canary.correr(cliente, TOKEN)
ck("0 fallos con el filtro sano en ensayo", fallos == 0, filas)
ck("los 6 de PAN y banda vuelven como 'ensayo_bloquearia'",
   sorted(f["caso"] for f in filas if f["obtenido"] == "ensayo_bloquearia")
   == sorted(canary._SIEMPRE_BLOQUEADOS), filas)
ck("en ensayo los 7 llegan a Anthropic (count_tokens)", len(falso.peticiones) == len(filas),
   len(falso.peticiones))

print("\n== un filtro que no detecta hace sonar el canary, en los dos modos ==")
_escanear = escaneo.escanear_peticion
escaneo.escanear_peticion = lambda cuerpo: escaneo.Resultado(enviar=cuerpo)  # ciego: nada que ver
try:
    for modo in ("aplicar", "ensayo"):
        with servidor_en_hilo(crear_filtro(AnthropicFalso(), modo=modo)) as url:
            with httpx.Client(base_url=url, timeout=10) as cliente:
                fallos, filas = canary.correr(cliente, TOKEN)
        ck(f"filtro ciego en {modo}: 6 fallos, todos 'reenviado'",
           fallos == 6 and all(f["obtenido"] == "reenviado" for f in filas if not f["ok"]), filas)
finally:
    escaneo.escanear_peticion = _escanear

print("\n== el canary no cuenta en las alarmas de sfb ==")
# Los metric filters de chd, sad-contexto, secreto, esquema y pan-respuesta
# miran evento=peticion o evento=hallazgo (modules/filtro-ia/observabilidad.tf).


class Captura(logging.Handler):
    def __init__(self):
        super().__init__()
        self.eventos = []

    def emit(self, record):
        self.eventos.append({k[4:]: v for k, v in record.__dict__.items() if k.startswith("ctx_")})


captura = Captura()
logging.getLogger("filtro-ia").addHandler(captura)
try:
    for modo in ("aplicar", "ensayo"):
        captura.eventos.clear()
        with servidor_en_hilo(crear_filtro(AnthropicFalso(), modo=modo)) as url:
            with httpx.Client(base_url=url, timeout=10) as cliente:
                fallos, filas = canary.correr(cliente, TOKEN)
        tipos = [e.get("evento") for e in captura.eventos]
        ck(f"{modo}: el canary sigue en 0 fallos", fallos == 0, filas)
        ck(f"{modo}: sus 7 peticiones quedan como canary_peticion",
           tipos.count("canary_peticion") == 7, tipos)
        ck(f"{modo}: ni 'peticion' ni 'hallazgo' (no suenan chd ni sad-contexto)",
           "peticion" not in tipos and "hallazgo" not in tipos, tipos)
        ck(f"{modo}: los hallazgos se registran igual, como canary_hallazgo",
           tipos.count("canary_hallazgo") >= 7, tipos)

    # Lo mismo que manda sfb, con el mismo PAN de prueba en otro texto o con algo
    # mas en el cuerpo: es una peticion normal y hace sonar chd.
    for nombre, cuerpo in [
        ("el PAN en otro texto", {"model": "m", "messages": [{"role": "user", "content": "pago 4111111111111111"}]}),
        ("el texto del canary con system", {"model": "m", "system": "x",
                                            "messages": [{"role": "user", "content": CASES[0][1]}]}),
        ("el texto del canary en dos mensajes", {"model": "m", "messages": [
            {"role": "user", "content": CASES[0][1]}, {"role": "user", "content": "hola"}]}),
        ("el texto del canary en un bloque", {"model": "m", "messages": [
            {"role": "user", "content": [{"type": "text", "text": CASES[0][1]}]}]}),
    ]:
        captura.eventos.clear()
        with servidor_en_hilo(crear_filtro(AnthropicFalso())) as url:
            with httpx.Client(base_url=url, timeout=10) as cliente:
                r = cliente.post("/v1/messages/count_tokens", json=cuerpo,
                                 headers={"x-api-key": TOKEN, "anthropic-version": "2023-06-01"})
        peticiones = [e for e in captura.eventos if e.get("evento") == "peticion"]
        ck(f"{nombre}: se bloquea y cuenta en chd (evento=peticion, bloq_chd>0)",
           r.status_code == 400 and len(peticiones) == 1 and peticiones[0].get("bloq_chd", 0) > 0,
           (r.status_code, [e.get("evento") for e in captura.eventos]))
finally:
    logging.getLogger("filtro-ia").removeHandler(captura)

with servidor_en_hilo(crear_filtro(AnthropicFalso())) as url:
    with httpx.Client(base_url=url, timeout=10) as cliente:
        fallos, filas = canary.correr(cliente, "token-equivocado")
ck("con un token equivocado nada cuenta como 'reenviado'",
   all(f["obtenido"] == "error_401" for f in filas) and fallos == len(filas), filas)

terminar()
