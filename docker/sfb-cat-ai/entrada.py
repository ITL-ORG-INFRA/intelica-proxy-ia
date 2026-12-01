"""Entrada del contenedor de sfb-cat-ai: credenciales desde archivos, despues
``fee-inference`` con los argumentos que se le pasen.

sfb lee todo del entorno (config.REQUIRED_VARS). Aqui se arman esas variables
a partir de los secrets del compose, que viven en un tmpfs del host:

- /run/secrets/filtro_token        -> ANTHROPIC_API_KEY. Es el token interno del
  filtro, no una llave de Anthropic: sfb nunca ve la real.
- /run/secrets/sfb_conexiones      -> JSON con FEE_INFERENCE_DB_CONNECTION_STRING
  y FEE_INFERENCE_LEGACY_CONNECTION_STRING (Server=relay-bd,1433;...).

ANTHROPIC_BASE_URL la pone el compose (http://filtro-ia:8080). El SDK la lee
cuando connect() no pasa base_url, asi que sfb no necesita cambios para esto.

Nunca se imprime un valor: si falta algo se dice que, no cuanto vale.
"""
import json
import os
import sys

TOKEN = os.environ.get("SFB_TOKEN_ARCHIVO", "/run/secrets/filtro_token")
CONEXIONES = os.environ.get("SFB_CONEXIONES_ARCHIVO", "/run/secrets/sfb_conexiones")
_CLAVES = ("FEE_INFERENCE_DB_CONNECTION_STRING", "FEE_INFERENCE_LEGACY_CONNECTION_STRING")


def main() -> None:
    entorno = dict(os.environ)
    with open(TOKEN, encoding="utf-8") as archivo:
        entorno["ANTHROPIC_API_KEY"] = archivo.read().strip()
    with open(CONEXIONES, encoding="utf-8") as archivo:
        conexiones = json.load(archivo)
    faltan = [c for c in _CLAVES if not str(conexiones.get(c, "")).strip()]
    if faltan:
        sys.exit("sfb_conexiones no trae: " + ", ".join(faltan)
                 + ". Cargar el secreto en Secrets Manager (ver modules/filtro-ia/README.md).")
    for clave in _CLAVES:
        entorno[clave] = conexiones[clave]
    if not entorno.get("ANTHROPIC_BASE_URL"):
        sys.exit("falta ANTHROPIC_BASE_URL: sfb no sale sin el filtro")
    os.execvpe("fee-inference", ["fee-inference", *sys.argv[1:]], entorno)


if __name__ == "__main__":
    main()
