"""filtro-ia: filtro sincrono entre sfb-cat-ai y la Messages API de Anthropic.

Reusa, sin cambiarlos, los modulos que ya corren y certifican el proxy por
lotes: src/sanitizer/{normalize,detectors}.py, src/sanitize.py, src/detect.py,
src/policy.py, src/verifier/detection2.py, src/common/logs.py y
src/canary/cases.py. Esos modulos se importan planos (``import detectors``),
igual que dentro de los zip de las Lambdas.

En la imagen van todos en un mismo directorio del PYTHONPATH. En el repo viven
en carpetas distintas, asi que aqui se agregan esas carpetas al path si los
modulos todavia no se pueden importar. No se toca nada si ya estan (imagen).
"""
from __future__ import annotations

import importlib.util
import os
import sys

_SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: carpetas del repo donde viven los modulos reusados
_CARPETAS = ("", "sanitizer", "verifier", "common", "canary")


def _preparar_path() -> None:
    if importlib.util.find_spec("detectors") is not None:
        return
    for carpeta in _CARPETAS:
        ruta = os.path.join(_SRC, carpeta) if carpeta else _SRC
        if os.path.isdir(ruta) and ruta not in sys.path:
            sys.path.append(ruta)


_preparar_path()

#: modulos reusados, con el nombre plano con el que se importan. El test
#: filtro_modulos_test.py compara su sha256 con el de src/ (T12).
MODULOS_REUSADOS = {
    "normalize.py": "sanitizer/normalize.py",
    "detectors.py": "sanitizer/detectors.py",
    "sanitize.py": "sanitize.py",
    "detect.py": "detect.py",
    "policy.py": "policy.py",
    "detection2.py": "verifier/detection2.py",
    "logs.py": "common/logs.py",
    "cases.py": "canary/cases.py",
}
