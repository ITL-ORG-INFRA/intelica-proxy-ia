"""El canary del filtro (P12) contra un filtro de verdad en un hilo.

    .venv/bin/python tests/filtro_canary_test.py
"""
import httpx
from filtro_dobles import TOKEN, AnthropicFalso, ck, crear_filtro, servidor_en_hilo, terminar

from filtro import acciones, canary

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

print("\n== un filtro que falla abierto hace sonar el canary ==")
falso = AnthropicFalso()
abierto = crear_filtro(falso, modo="ensayo")  # en ensayo reenvia count_tokens aunque bloquearia
with servidor_en_hilo(abierto) as url:
    with httpx.Client(base_url=url, timeout=10) as cliente:
        fallos, filas = canary.correr(cliente, TOKEN)
ck("con el filtro en ensayo, el canary cuenta 6 fallos", fallos == 6, filas)

with servidor_en_hilo(crear_filtro(AnthropicFalso())) as url:
    with httpx.Client(base_url=url, timeout=10) as cliente:
        fallos, filas = canary.correr(cliente, "token-equivocado")
ck("con un token equivocado nada cuenta como 'reenviado'",
   all(f["obtenido"] == "error_401" for f in filas) and fallos == len(filas), filas)

terminar()
