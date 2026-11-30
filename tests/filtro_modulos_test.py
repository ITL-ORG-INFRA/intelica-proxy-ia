"""T12: los modulos reusados en la imagen son byte a byte los de src/.

En el repo compara src/ consigo mismo a traves del mapa MODULOS_REUSADOS (y
falla si el mapa apunta a un archivo que ya no existe). En la etapa de pruebas
de la imagen, FILTRO_DIR_POLITICAS apunta al directorio plano donde la imagen
copio los modulos, y la comparacion es la que importa.

    .venv/bin/python tests/filtro_modulos_test.py
"""
import hashlib
import os

from filtro_dobles import REPO, ck, terminar

from filtro import MODULOS_REUSADOS


def sha(ruta):
    with open(ruta, "rb") as archivo:
        return hashlib.sha256(archivo.read()).hexdigest()


destino = os.environ.get("FILTRO_DIR_POLITICAS")
print("comparando contra:", destino or "src/ (sin imagen)")
for plano, origen in sorted(MODULOS_REUSADOS.items()):
    fuente = os.path.join(REPO, "src", origen)
    ck(f"existe src/{origen}", os.path.isfile(fuente))
    if destino and os.path.isfile(fuente):
        copia = os.path.join(destino, plano)
        ck(f"{plano} en la imagen == src/{origen}",
           os.path.isfile(copia) and sha(copia) == sha(fuente))

terminar()
