"""Carga y validación de los datos estructurados."""

from __future__ import annotations

import json
from functools import lru_cache

from asignacion.config import cargar_config
from asignacion.schemas import Asignacion, Persona, Proyecto


def _leer(nombre: str):
    ruta = cargar_config().ruta("datos_raw") / nombre
    if not ruta.exists():
        raise FileNotFoundError(f"No existe {ruta}. Ejecutá `make datos` primero.")
    return json.loads(ruta.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def cargar_personas() -> tuple[Persona, ...]:
    return tuple(Persona(**p) for p in _leer("personas.json"))


@lru_cache(maxsize=1)
def cargar_proyectos() -> tuple[Proyecto, ...]:
    return tuple(Proyecto(**p) for p in _leer("proyectos.json"))


def cargar_proyectos_activos(semana: int | None = None) -> tuple[Proyecto, ...]:
    semana = semana or cargar_config().get_path("proyecto.semana_simulacion")
    return tuple(p for p in cargar_proyectos() if p.activo_en(semana))


def cargar_asignacion_base() -> list[Asignacion]:
    return [Asignacion(**a) for a in _leer("asignacion_base.json")]


def indice_personas() -> dict[str, Persona]:
    return {p.id: p for p in cargar_personas()}


def indice_proyectos() -> dict[str, Proyecto]:
    return {p.id: p for p in cargar_proyectos()}
