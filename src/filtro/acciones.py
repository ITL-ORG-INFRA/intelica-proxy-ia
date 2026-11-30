"""Que hace el filtro con cada regla. Una sola fuente, solo dato.

Pasar una regla de ``registrar`` a ``bloquear`` (o al reves) es cambiar una
linea aqui y publicar una imagen nueva. El canary lee esta misma tabla para
saber que veredicto esperar de cada caso.

Clases: cada una tiene su campo en el log y su alarma. CHD despierta a una
persona; ESQUEMA solo pide actualizar la politica. No se mezclan, por la misma
razon que en sanitize.SEVERITY.

Decisiones del plan (salidas/2026-11-28/plan-filtro-ia-sincrono.md, §2):
- D2: CVV y PIN en contexto -> registrar con alarma, hasta medir el ensayo.
- D3: detection2 -> solo metrica.
- D11: datos personales -> registrar; secretos -> bloquear.
"""
from __future__ import annotations

from typing import Dict, Tuple

BLOQUEAR = "bloquear"
REGISTRAR = "registrar"

CHD = "CHD"
SAD_CONTEXTO = "SAD_CONTEXTO"
ESQUEMA = "ESQUEMA"
SECRETO = "SECRETO"
DATO_PERSONAL = "DATO_PERSONAL"
METRICA = "METRICA"

#: regla -> (accion, clase)
ACCIONES: Dict[str, Tuple[str, str]] = {
    # --- sanitize.validate_line (prefijo vl.) ---------------------------------
    "vl.pan": (BLOQUEAR, CHD),
    "vl.sad.track1": (BLOQUEAR, CHD),
    "vl.sad.track2": (BLOQUEAR, CHD),
    "vl.sad.cvv": (REGISTRAR, SAD_CONTEXTO),   # D2. detect.py marca "Lucid: 2024"
    "vl.field_name": (BLOQUEAR, CHD),
    "vl.schema.content_blocks": (BLOQUEAR, ESQUEMA),
    "vl.schema.unknown_key": (BLOQUEAR, ESQUEMA),
    "vl.schema.malformed": (BLOQUEAR, ESQUEMA),

    # --- sanitizer/detectors.py (las Lambdas de produccion) -------------------
    "pan": (BLOQUEAR, CHD),
    "sad_track": (BLOQUEAR, CHD),
    "sad_cvv": (REGISTRAR, SAD_CONTEXTO),      # D2
    "sad_pin": (REGISTRAR, SAD_CONTEXTO),      # D2
    "binary": (BLOQUEAR, CHD),
    "campo": (BLOQUEAR, CHD),

    # --- envoltorio.py --------------------------------------------------------
    "esquema.bloque": (BLOQUEAR, ESQUEMA),
    "esquema.rol": (BLOQUEAR, ESQUEMA),
    "esquema.valor": (BLOQUEAR, ESQUEMA),
    "esquema.beta": (BLOQUEAR, ESQUEMA),
    "esquema.cabecera": (BLOQUEAR, ESQUEMA),

    # --- secretos.py (D-1) ----------------------------------------------------
    "secreto.anthropic": (BLOQUEAR, SECRETO),
    "secreto.aws": (BLOQUEAR, SECRETO),
    "secreto.llave_privada": (BLOQUEAR, SECRETO),
    "secreto.cadena_conexion": (BLOQUEAR, SECRETO),
    "secreto.jwt": (BLOQUEAR, SECRETO),
    "secreto.github": (BLOQUEAR, SECRETO),
    "secreto.slack": (BLOQUEAR, SECRETO),

    # --- datos_personales.py (D-2 a D-7) --------------------------------------
    "dp.correo": (REGISTRAR, DATO_PERSONAL),
    "dp.dni": (REGISTRAR, DATO_PERSONAL),
    "dp.ruc": (REGISTRAR, DATO_PERSONAL),
    "dp.ruc_persona": (REGISTRAR, DATO_PERSONAL),
    "dp.ce_pasaporte": (REGISTRAR, DATO_PERSONAL),
    "dp.telefono": (REGISTRAR, DATO_PERSONAL),
    "dp.iban": (REGISTRAR, DATO_PERSONAL),
    "dp.cci": (REGISTRAR, DATO_PERSONAL),

    # --- verifier/detection2.py (D3) ------------------------------------------
    "d2.pan": (REGISTRAR, METRICA),
}

#: tipo de error que ve sfb cuando una clase bloquea
TIPO_ERROR = {
    CHD: "filtro_ia_chd",
    ESQUEMA: "filtro_ia_esquema",
    SECRETO: "filtro_ia_secreto",
    SAD_CONTEXTO: "filtro_ia_chd",
    DATO_PERSONAL: "filtro_ia_dato_personal",
    METRICA: "filtro_ia_chd",
}

#: tipo de error cuando lo que bloquea esta en la respuesta del modelo
TIPO_ERROR_RESPUESTA = "filtro_ia_pan_en_respuesta"


def accion(regla: str) -> Tuple[str, str]:
    """Una regla que no esta en la tabla bloquea: falla cerrado."""
    return ACCIONES.get(regla, (BLOQUEAR, CHD))


def bloquea(regla: str) -> bool:
    return accion(regla)[0] == BLOQUEAR
