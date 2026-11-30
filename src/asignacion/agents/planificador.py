"""Agente planificador: interpreta la consulta y ejecuta la simulación con el motor (herramienta)."""

from __future__ import annotations

import re
import unicodedata

from pydantic import ValidationError

from asignacion.data.cargar import (
    cargar_asignacion_base,
    cargar_personas,
    cargar_proyectos_activos,
)
from asignacion.llm.cliente import ClienteLLM, ErrorLLM, uso_estimado
from asignacion.logging_utils import obtener_logger
from asignacion.motor.solver import resolver
from asignacion.prompts.prompts import PLANIFICADOR
from asignacion.schemas import CambioDisponibilidad, Exclusion, Interpretacion, ResultadoSimulacion

log = obtener_logger(__name__)

_AUSENCIA = re.compile(r"ausent|licencia|vacacion|capacitaci|\bbaja\b|enferm|"
                       r"no (est|viene|trabaja)|sale de|se va\b", re.IGNORECASE)
_DE_A = re.compile(r"de\s+(\d{1,2})\s+a\s+(\d{1,2})")
_HORAS = re.compile(r"(\d{1,2})\s*(?:h\b|hs\b|horas)")


def _sin_acentos(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def interpretar_determinista(consulta: str) -> Interpretacion:
    """Intérprete basado en reglas: se usa en modo mock y como respaldo si el LLM falla."""
    nombres = {_sin_acentos(p.nombre): p for p in cargar_personas()}
    cambios: dict[str, int] = {}
    pendientes: list[str] = []  # personas nombradas a las que todavía no se les asignó un valor
    ultimos: list[str] = []     # personas del último cambio aplicado (para "..., queda con 18 horas")
    for segmento in re.split(r",|;|\by\b|\.|\?", _sin_acentos(consulta)):
        pendientes += [p.id for n, p in nombres.items() if re.search(rf"\b{n}\b", segmento)]
        valor = None
        if m := _DE_A.search(segmento):
            valor = int(m.group(2))
        elif m := _HORAS.search(segmento):  # una cantidad explícita de horas prevalece
            valor = int(m.group(1))
        elif _AUSENCIA.search(segmento):
            valor = 0
        if valor is None:
            continue
        destino = pendientes or ultimos
        for pid in destino:
            cambios[pid] = valor
        ultimos, pendientes = destino, []
    if not cambios:
        return Interpretacion(cambios=[], entendida=False,
                              motivo="No identifiqué un cambio de disponibilidad de una persona del equipo.")
    return Interpretacion(cambios=[CambioDisponibilidad(persona_id=k, horas_nuevas=v) for k, v in cambios.items()])


def interpretar(consulta: str, llm: ClienteLLM) -> tuple[Interpretacion, dict]:
    if llm.es_mock:
        res = interpretar_determinista(consulta)
        return res, uso_estimado("chico", PLANIFICADOR, consulta, res.model_dump_json())
    personas = "\n".join(f"{p.id}, {p.nombre} {p.apellido}, {p.horas_semanales}" for p in cargar_personas())
    try:
        datos, uso = llm.completar(PLANIFICADOR.format(personas=personas), consulta, tamano="chico")
        res = Interpretacion.model_validate(datos)
    except (ErrorLLM, ValidationError) as e:
        log.warning("Interpretación con LLM falló, uso el intérprete determinista: %s", e)
        res, uso = interpretar_determinista(consulta), {"modelo": "fallback", "tokens_entrada": 0,
                                                         "tokens_salida": 0, "costo_usd": 0.0}
    validos = {p.id for p in cargar_personas()}
    res.cambios = [c for c in res.cambios if c.persona_id in validos]  # salida validada contra el dataset
    return res, uso


# --- Herramientas: lista blanca de lo único que el agente puede ejecutar -------------------------
def _simular(cambios: list[CambioDisponibilidad], exclusiones: list[Exclusion]) -> ResultadoSimulacion:
    disponibilidad = {c.persona_id: c.horas_nuevas for c in cambios}
    return resolver(cargar_personas(), cargar_proyectos_activos(), base=cargar_asignacion_base(),
                    disponibilidad=disponibilidad, exclusiones=exclusiones)


HERRAMIENTAS = {"simular_asignacion": _simular}


def invocar_herramienta(nombre: str, **argumentos) -> ResultadoSimulacion:
    if nombre not in HERRAMIENTAS:
        raise PermissionError(f"Herramienta no permitida: {nombre}")
    cambios = [CambioDisponibilidad.model_validate(c) for c in argumentos.get("cambios", [])]
    exclusiones = [Exclusion.model_validate(e) for e in argumentos.get("exclusiones", [])]
    log.info("Herramienta %s: %d cambios, %d exclusiones", nombre, len(cambios), len(exclusiones))
    return HERRAMIENTAS[nombre](cambios, exclusiones)
