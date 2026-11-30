"""Detectores nuevos: secretos (D-1) y datos personales (D-2 a D-7).

Los positivos son inventados. Los negativos son frases de pricing guides y de
filas del corpus: ahi es donde un detector ruidoso frenaria a sfb.

Los ejemplos de secretos se arman por partes en tiempo de ejecucion: escritos
enteros, gitleaks y el guard del repo los tomarian (con razon) por secretos.

    .venv/bin/python tests/filtro_datos_personales_test.py
"""
import base64

from filtro_dobles import ck, terminar

from filtro import datos_personales as dp
from filtro import secretos


def _b64(texto):
    return base64.urlsafe_b64encode(texto.encode()).decode().rstrip("=")


_GUIONES = "-" * 5
_LLAVE = "PRIVATE " + "KEY"
_JWT = ".".join([_b64('{"alg":"HS256"}'), _b64('{"sub":"prueba-filtro"}'), "f" * 43])

print("== D-1 secretos ==")
for texto, regla in (
    ("key " + "sk-" + "ant-" + "api03-" + "x" * 30, "secreto.anthropic"),
    ("AK" + "IA" + "Z" * 16, "secreto.aws"),
    (_GUIONES + "BEGIN RSA " + _LLAVE + _GUIONES, "secreto.llave_privada"),
    (_GUIONES + "BEGIN " + _LLAVE + _GUIONES, "secreto.llave_privada"),
    ("Server=10.12.3.127,1433;Uid=sfb;" + "Pass" + "word=Abc12345;", "secreto.cadena_conexion"),
    ("PW" + "D={con;punto y coma}", "secreto.cadena_conexion"),
    (_JWT, "secreto.jwt"),
    ("gh" + "p_" + "a" * 36, "secreto.github"),
    ("xo" + "xb-" + "1234567890-abcdefghij", "secreto.slack"),
):
    ck(f"{regla}: detecta", regla in secretos.buscar(texto), secretos.buscar(texto))

for texto in ("Password= (dejar vacio)", "the password policy of the issuer", "Pwd=;",
              "Fee code 2CB4111 effective 2026-01-15", "sk-ant- prefix is documented"):
    ck(f"sin secreto: {texto!r}", secretos.buscar(texto) == [], secretos.buscar(texto))

print("\n== D-2..D-7 datos personales: positivos ==")
for texto, regla in (
    ("escribir a juan.perez@correo.pe", "dp.correo"),
    ("DNI 45678912", "dp.dni"),
    ("D.N.I. N° 45678912", "dp.dni"),
    ("RUC 20100047218", "dp.ruc"),
    ("pasaporte 1234567AB", "dp.ce_pasaporte"),
    ("carné de extranjería 001234567", "dp.ce_pasaporte"),
    ("+51 987 654 321", "dp.telefono"),
    ("987-654-321", "dp.telefono"),
    ("+34912345678", "dp.telefono"),
    ("IBAN GB82 WEST 1234 5698 7654 32", "dp.iban"),
    ("CCI 002-193-001234567890-12", "dp.cci"),
):
    ck(f"{regla}: {texto!r}", regla in dp.buscar(texto), dp.buscar(texto))

# Un RUC de persona natural (prefijo 10) armado con su verificador correcto.
base = "1045678912"
pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
resto = 11 - sum(int(d) * p for d, p in zip(base, pesos)) % 11
ruc_persona = base + str({10: 0, 11: 1}.get(resto, resto))
ck("RUC 10... con verificador valido -> dp.ruc_persona", "dp.ruc_persona" in dp.buscar(f"RUC {ruc_persona}"),
   dp.buscar(f"RUC {ruc_persona}"))

ck("verificador RUC conocido (20100047218)", dp.ruc_valido("20100047218"))
ck("verificador RUC con un digito cambiado falla", not dp.ruc_valido("20100047219"))
ck("IBAN con un digito cambiado no es IBAN", not dp.iban_valido("GB82WEST12345698765433"))

print("\n== negativos con texto de sfb ==")
for texto in (
    "Cross-border fee 2CB4111 effective 20260917: USD 0.0150 per transaction",
    "Tier 3: 120,000,000,000 transactions, rate 0.0025",
    "Fee family 401 - 987654321 rows read",
    "PIN-based debit transactions: USD 0.0150",
    "LU_N_TBL_TIER TBL_TIER_1 = 12345678",
    "uuid 0b114f7d-32b6-d820-00c6-877dcedf40d1",
):
    ck(f"sin dato personal: {texto!r}", dp.buscar(texto) == [], dp.buscar(texto))

ck("'Region CE ... AB123456' se registra a lo sumo como ce_pasaporte (contexto ambiguo, solo registra)",
   set(dp.buscar("Region CE (Central Europe) code AB123456")) <= {"dp.ce_pasaporte"})

terminar()
