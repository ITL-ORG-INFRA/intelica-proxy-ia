"""D-1: secretos y credenciales en el contenido. Se bloquean.

Patrones de alta precision. La conexion de sfb a SQL (``Password=``) vive en el
mismo proceso que arma los prompts: un error de logging que termine en un
``tool_result`` la mandaria a un tercero.

Como en detectors.py, se devuelve el nombre de la regla y nunca el valor.
"""
from __future__ import annotations

import re
from typing import List, Tuple

_PATRONES: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("secreto.anthropic", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("secreto.aws", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("secreto.llave_privada", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
    # Password=..., Pwd=... de una cadena ODBC/ADO. El valor tiene que existir:
    # "Password=" solo, o seguido de ';', no es un secreto.
    ("secreto.cadena_conexion",
     re.compile(r"(?i)\b(?:password|pwd)\s*=\s*(?:'[^']{3,}'|\"[^\"]{3,}\"|\{[^}]{3,}\}|[^;\s'\"{(][^;\s'\"]{2,})")),
    ("secreto.jwt",
     re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("secreto.github", re.compile(r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{22,}")),
    ("secreto.slack", re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}")),
)


def buscar(texto: str) -> List[str]:
    """Reglas de secreto que aparecen en ``texto`` (ya normalizado)."""
    if not texto:
        return []
    return [regla for regla, patron in _PATRONES if patron.search(texto)]
