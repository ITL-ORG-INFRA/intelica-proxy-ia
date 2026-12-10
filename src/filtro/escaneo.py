"""Une todas las capas y decide (D1-b del plan).

Peticion:
  1. Estructura por rol y valores cerrados        (envoltorio.py)
  2. Normalizacion de lo que escribio sfb          (capa 0, normalize.py)
  3. Capas 1 y 2 sobre la linea envuelta           (sanitize.validate_line + POLICY_SINCRONA)
  4. Capa 2 de produccion sobre cada clave         (detectors.forbidden_field)
  5. Capas 3, 4 y 5 sobre cada texto normalizado   (detectors.scan_text)
  6. Secretos (D-1) y datos personales (D-2..D-7)  (secretos.py, datos_personales.py)
  7. detection2 como metrica                       (verifier/detection2.py)
  8. Los pasos 4 a 7 otra vez, sobre el texto original sin normalizar

Se escanean las dos formas y se envia la original: si la peticion pasa, llega a
Anthropic con el mismo contenido que mando sfb. La forma normalizada atrapa lo
disfrazado (un PAN en ancho completo o cortado con zero-width); la original,
lo que la normalizacion pudiera haber alterado.

Respuesta: lo mismo de 4 a 7 sobre los bloques que devolvio el modelo.

Nada de aqui devuelve un valor detectado: solo regla, ruta y detalle (marca,
longitud), como detectors.Finding.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import detection2
import detectors
from normalize import normalize
from sanitize import validate_line

from filtro import acciones, datos_personales, envoltorio, secretos
from filtro.politica_sincrona import POLICY_SINCRONA

#: capa de cada regla de validate_line
_CAPA_VL = {"pan": 3, "sad.track1": 4, "sad.track2": 4, "sad.cvv": 4, "field_name": 2}


@dataclass(frozen=True)
class Hallazgo:
    regla: str
    ruta: str
    capa: int
    detalle: str = ""

    @property
    def accion(self) -> str:
        return acciones.accion(self.regla)[0]

    @property
    def clase(self) -> str:
        return acciones.accion(self.regla)[1]

    @property
    def bloquea(self) -> bool:
        return self.accion == acciones.BLOQUEAR

    def como_dict(self) -> Dict[str, Any]:
        return {"capa": self.capa, "regla": self.regla, "ruta": self.ruta,
                "detalle": self.detalle, "accion": self.accion, "clase": self.clase}


@dataclass
class Resultado:
    hallazgos: List[Hallazgo] = field(default_factory=list)
    enviar: Optional[dict] = None

    @property
    def bloqueantes(self) -> List[Hallazgo]:
        return [h for h in self.hallazgos if h.bloquea]

    @property
    def bloquea(self) -> bool:
        return bool(self.bloqueantes)

    def tipo_error(self) -> str:
        """El tipo de error que ve sfb. CHD gana sobre SECRETO y este sobre ESQUEMA:
        si hay de las tres, la alarma que importa es la de tarjeta."""
        clases = {h.clase for h in self.bloqueantes}
        for clase in (acciones.CHD, acciones.SECRETO, acciones.ESQUEMA):
            if clase in clases:
                return acciones.TIPO_ERROR[clase]
        return acciones.TIPO_ERROR[acciones.CHD]

    def mensaje(self) -> str:
        """Para el cuerpo del 400: capa, regla y ruta del primero. Sin valores.
        Se prefiere uno propio sobre uno de validate_line: su ruta lleva el
        indice del mensaje y del bloque, y validate_line los normaliza a []."""
        primero = sorted(self.bloqueantes, key=lambda h: h.regla.startswith("vl."))[0]
        extra = len(self.bloqueantes) - 1
        texto = f"filtro-ia: capa {primero.capa}, regla {primero.regla}, ruta {primero.ruta}"
        return texto + (f" (+{extra} mas)" if extra > 0 else "")

    def conteo_por_clase(self) -> Dict[str, int]:
        conteo: Dict[str, int] = {}
        for h in self.hallazgos:
            conteo[h.clase] = conteo.get(h.clase, 0) + 1
        return conteo


def _sin_duplicados(hallazgos: Iterable[Hallazgo]) -> List[Hallazgo]:
    vistos: Set[Tuple[str, str]] = set()
    unicos: List[Hallazgo] = []
    for h in hallazgos:
        if (h.regla, h.ruta) in vistos:
            continue
        vistos.add((h.regla, h.ruta))
        unicos.append(h)
    return unicos


def escanear_texto(texto: str, ruta: str, opaco: bool = False,
                   normalizar: bool = True) -> List[Hallazgo]:
    """Capas 3-5, secretos, datos personales y detection2 sobre un texto,
    normalizado o tal cual llego."""
    normal = normalize(texto) if normalizar else texto
    if opaco:
        encontrados = detectors.find_pans(normal, ruta) + detectors.find_sad(normal, ruta)
        return [Hallazgo(f.type, ruta, f.layer, f.detail) for f in encontrados]

    hallazgos = [Hallazgo(f.type, ruta, f.layer, f.detail)
                 for f in detectors.scan_text(normal, ruta)]
    hallazgos += [Hallazgo(regla, ruta, 6) for regla in secretos.buscar(normal)]
    hallazgos += [Hallazgo(regla, ruta, 7) for regla in datos_personales.buscar(normal)]
    for pan in detection2.pans_in_stream(normal):
        hallazgos.append(Hallazgo("d2.pan", ruta, 3, f"{pan['brand']}/{pan['longitud']}d"))
    return hallazgos


def _escanear_arbol(nodo: Any, ruta: str, normalizar: bool = True) -> List[Hallazgo]:
    hallazgos: List[Hallazgo] = []
    for ruta_clave, clave in envoltorio.claves(nodo, ruta):
        if detectors.forbidden_field(clave):
            hallazgos.append(Hallazgo("campo", ruta_clave, 2))
        hallazgos.extend(h for h in escanear_texto(clave, ruta_clave + "{clave}", normalizar=normalizar)
                         if h.regla in ("pan", "sad_track"))
    for ruta_texto, texto, opaco in envoltorio.textos(nodo, ruta):
        hallazgos.extend(escanear_texto(texto, ruta_texto, opaco, normalizar))
    return hallazgos


def escanear_peticion(cuerpo: Any) -> Resultado:
    """Escanea el cuerpo de una peticion en su forma normalizada y en la
    original. Lo que se envia, si pasa, es el cuerpo original: el mismo dict
    que se escaneo, sin normalizar."""
    estructura = [Hallazgo(regla, ruta, 1) for regla, ruta in envoltorio.revisar_estructura(cuerpo)]
    if not isinstance(cuerpo, dict):
        return Resultado(hallazgos=estructura)

    normalizado = envoltorio.normalizar_para_escaneo(cuerpo)

    linea = json.dumps({"custom_id": "filtro-ia", "params": normalizado}, ensure_ascii=False)
    veredicto = validate_line(linea, 1, POLICY_SINCRONA)
    de_validate = [Hallazgo("vl." + f.rule, f.path, _CAPA_VL.get(f.rule, 1))
                   for f in veredicto.findings]

    hallazgos = _sin_duplicados(estructura + de_validate
                                + _escanear_arbol(normalizado, "$")
                                + _escanear_arbol(cuerpo, "$", normalizar=False))
    return Resultado(hallazgos=hallazgos, enviar=cuerpo)


def escanear_respuesta(contenido: Any, ruta: str = "$.content") -> Resultado:
    """Segundo pase (P10) sobre los bloques que devolvio el modelo, o sobre el
    cuerpo de un error de Anthropic, que puede citar la entrada."""
    return Resultado(hallazgos=_sin_duplicados(_escanear_arbol(contenido, ruta)))
