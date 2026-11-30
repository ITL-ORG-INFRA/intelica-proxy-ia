"""D-2 a D-7: datos personales (Peru). Al inicio solo se registran (D11).

Referencia supuesta, a confirmar con Legal: Ley N.° 29733 (minimizacion y
seguridad; flujo transfronterizo). Las fuentes de sfb no tienen datos de
personas naturales, asi que estos detectores son tripwires: si algo salta,
cambio la fuente.

Donde un numero suelto es indistinguible de un codigo, una fecha o un importe,
se exige contexto (la palabra DNI, CCI, pasaporte...) o un digito verificador.
Se devuelve el nombre de la regla, nunca el valor.
"""
from __future__ import annotations

import re
from typing import List

_CORREO = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}\b")

#: DNI: 8 digitos solo junto a la palabra
_DNI = re.compile(
    r"(?i)\b(?:dni|d\.\s?n\.\s?i\.?|documento\s+nacional\s+de\s+identidad|documento\s+de\s+identidad)"
    r"[^\w]{0,20}?(?:n[°º.o]*\s*)?(\d{8})(?!\d)")

#: RUC: 11 digitos con prefijo valido; se confirma con el modulo 11
_RUC = re.compile(r"(?<!\d)((?:10|15|16|17|20)\d{9})(?!\d)")
_RUC_PESOS = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)

#: carne de extranjeria o pasaporte: solo en contexto, 8-12 alfanumericos con algun digito
_CE_PASAPORTE = re.compile(
    r"(?i)\b(?:c\.?\s?e\.?|carn[eé]\s+de\s+extranjer[ií]a|pasaporte|passport)\b"
    r"[^\w]{0,12}?(?:n[°º.o]*\s*)?([A-Z0-9]{8,12})\b")

#: telefonos: +51 con movil, movil peruano con separadores, o E.164 con '+'
_TELEFONO = re.compile(
    r"(?<![\w+])\+51[\s-]?9\d{2}[\s-]?\d{3}[\s-]?\d{3}(?!\d)"
    r"|(?<![\d+])9\d{2}[ -]\d{3}[ -]\d{3}(?![\d])"
    r"|(?<![\w+])\+[1-9]\d{7,14}(?!\d)")

#: IBAN: pais + 2 digitos de control + 11 a 30 alfanumericos, con o sin espacios
_IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?)\b")

#: CCI: 20 digitos junto a la palabra. El algoritmo del verificador del CCI
#: queda *a confirmar*, asi que se exige el contexto en vez de un checksum
#: inventado. 20 digitos nunca son un PAN (maximo 19).
_CCI = re.compile(
    r"(?i)\b(?:cci|c[oó]digo\s+de\s+cuenta\s+interbancaria|cuenta\s+interbancaria)\b"
    r"[^\d]{0,20}(\d{3}[ -]?\d{3}[ -]?\d{12}[ -]?\d{2})(?!\d)")


def ruc_valido(numero: str) -> bool:
    """Digito verificador del RUC (modulo 11)."""
    if len(numero) != 11 or not numero.isdigit():
        return False
    suma = sum(int(d) * p for d, p in zip(numero[:10], _RUC_PESOS))
    resto = 11 - (suma % 11)
    verificador = {10: 0, 11: 1}.get(resto, resto)
    return verificador == int(numero[10])


def iban_valido(iban: str) -> bool:
    """Control ISO 13616: mover los 4 primeros al final y modulo 97 == 1."""
    limpio = iban.replace(" ", "").upper()
    if not 15 <= len(limpio) <= 34:
        return False
    reordenado = limpio[4:] + limpio[:4]
    numero = "".join(str(int(c, 36)) for c in reordenado)
    return int(numero) % 97 == 1


def buscar(texto: str) -> List[str]:
    """Reglas de dato personal que aparecen en ``texto`` (ya normalizado)."""
    if not texto:
        return []
    reglas: List[str] = []
    if _CORREO.search(texto):
        reglas.append("dp.correo")
    if _DNI.search(texto):
        reglas.append("dp.dni")
    for match in _RUC.finditer(texto):
        numero = match.group(1)
        if ruc_valido(numero):
            reglas.append("dp.ruc_persona" if numero.startswith("10") else "dp.ruc")
            break
    for match in _CE_PASAPORTE.finditer(texto):
        if any(c.isdigit() for c in match.group(1)):
            reglas.append("dp.ce_pasaporte")
            break
    if _TELEFONO.search(texto):
        reglas.append("dp.telefono")
    for match in _IBAN.finditer(texto):
        if iban_valido(match.group(1)):
            reglas.append("dp.iban")
            break
    if _CCI.search(texto):
        reglas.append("dp.cci")
    return reglas
