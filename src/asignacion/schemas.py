"""Modelos de datos compartidos (validados con Pydantic)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Persona(BaseModel):
    id: str
    nombre: str
    apellido: str
    rol: str
    horas_semanales: int = Field(ge=0, le=60)
    antiguedad_meses: int = Field(ge=0)
    habilidades: dict[str, int]  # habilidad -> nivel 1..5


class Proyecto(BaseModel):
    id: str
    nombre: str
    cliente: str
    semana_inicio: int
    duracion_semanas: int
    critico: bool
    nivel_minimo: int = Field(ge=1, le=5)
    requerimientos: dict[str, int]  # habilidad -> horas semanales

    def activo_en(self, semana: int) -> bool:
        return self.semana_inicio <= semana < self.semana_inicio + self.duracion_semanas


class Asignacion(BaseModel):
    persona_id: str
    proyecto_id: str
    habilidad: str
    horas: int


class CambioDisponibilidad(BaseModel):
    """Única acción que el planificador puede pedirle al motor (superficie mínima)."""

    persona_id: str
    horas_nuevas: int = Field(ge=0, le=60)


class Interpretacion(BaseModel):
    cambios: list[CambioDisponibilidad]
    entendida: bool = True
    motivo: str = ""


class Exclusion(BaseModel):
    persona_id: str
    proyecto_id: str
    motivo: str = ""


class Faltante(BaseModel):
    proyecto_id: str
    habilidad: str
    horas: int


class CambioAsignacion(BaseModel):
    persona_id: str
    proyecto_id: str
    horas_antes: int
    horas_despues: int


class ResultadoSimulacion(BaseModel):
    estado: str
    factible: bool
    asignaciones: list[Asignacion]
    faltantes: list[Faltante]
    cambios: list[CambioAsignacion] = []
    tiempo_s: float = 0.0


class Correccion(BaseModel):
    # El verificador solo puede pedir exclusiones: de un proyecto puntual o de todos los críticos.
    accion: Literal["excluir", "excluir_de_criticos"]
    persona_id: str
    proyecto_id: str = ""
    regla_id: str = ""


class Verificacion(BaseModel):
    aprobado: bool
    observaciones: list[str] = []
    correcciones: list[Correccion] = []
    citas: list[str] = []  # ids de chunks recuperados


class MensajeAgente(BaseModel):
    """Mensaje estructurado entre agentes; se valida antes de entregarse."""

    de: Literal["planificador", "verificador", "orquestador"]
    para: Literal["planificador", "verificador", "orquestador"]
    tipo: Literal["resultado", "correccion", "aprobacion"]
    contenido: dict


class Chunk(BaseModel):
    id: str
    texto: str
    metadata: dict
    score: float = 0.0
