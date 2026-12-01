"""El canary del filtro (P12) contra un filtro de verdad en un hilo.

    .venv/bin/python tests/filtro_canary_test.py
"""
import httpx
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

with servidor_en_hilo(crear_filtro(AnthropicFalso())) as url:
    with httpx.Client(base_url=url, timeout=10) as cliente:
        fallos, filas = canary.correr(cliente, "token-equivocado")
ck("con un token equivocado nada cuenta como 'reenviado'",
   all(f["obtenido"] == "error_401" for f in filas) and fallos == len(filas), filas)

terminar()
