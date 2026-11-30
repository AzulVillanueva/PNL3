"""Genera los datos sintéticos de una gerencia de proyectos (semilla fija, reproducible).

Salidas en data/raw/:
  personas.json, proyectos.json, asignacion_base.json
  reglas/*.md      políticas de asignación versionadas (v1 reemplazada por v2)
  perfiles/*.md    un perfil por persona
  historial/*.md   proyectos anteriores vinculados a sus participantes
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from asignacion.config import cargar_config
from asignacion.logging_utils import obtener_logger

log = obtener_logger(__name__)

SEMILLA = 42
HABILIDADES = ["python", "sql", "ml", "bi", "cloud", "frontend", "qa", "gestion"]
NOMBRES = [
    ("Ana", "Gómez"), ("Bruno", "Pereyra"), ("Carla", "Ibáñez"), ("Diego", "Ferreyra"),
    ("Elena", "Suárez"), ("Facundo", "Ríos"), ("Gabriela", "Molina"), ("Hernán", "Castro"),
    ("Inés", "Ledesma"), ("Julián", "Acosta"), ("Karina", "Benítez"), ("Lucas", "Domínguez"),
    ("Marina", "Quiroga"), ("Nicolás", "Vera"), ("Olivia", "Paz"), ("Pablo", "Ojeda"),
    ("Rocío", "Medina"), ("Santiago", "Luna"), ("Tamara", "Godoy"), ("Ulises", "Rojas"),
    ("Valeria", "Navarro"), ("Walter", "Sosa"), ("Ximena", "Correa"), ("Yamila", "Ortiz"),
    ("Zoe", "Herrera"), ("Agustín", "Figueroa"), ("Belén", "Giménez"), ("Camila", "Aguirre"),
    ("Damián", "Peralta"),
]
JUNIORS = {"Ximena", "Yamila", "Zoe", "Belén", "Damián"}  # < 6 meses de antigüedad
ROLES = {
    "python": "Desarrollador/a backend", "sql": "Ingeniero/a de datos", "ml": "Científico/a de datos",
    "bi": "Analista BI", "cloud": "Ingeniero/a cloud", "frontend": "Desarrollador/a frontend",
    "qa": "Analista QA", "gestion": "Líder de proyecto",
}
CLIENTES = ["Banco Austral", "Retail Norte", "Salud Integral", "Energía Pampa", "Seguros del Plata",
            "Logística Sur", "Telco Andina", "Agro Litoral"]
TIPOS = ["Tablero de indicadores", "Migración a la nube", "Modelo predictivo", "Portal web",
         "Automatización de pruebas", "Data lake", "Integración de sistemas", "Reportería regulatoria"]


def _personas(rnd: random.Random) -> list[dict]:
    personas = []
    for i, (nombre, apellido) in enumerate(NOMBRES, start=1):
        n_hab = rnd.randint(2, 4)
        # ml es una habilidad escasa: solo la tienen algunas personas.
        pool = [h for h in HABILIDADES if h != "ml"]
        habs = rnd.sample(pool, n_hab)
        habilidades = {h: rnd.randint(2, 5) for h in habs}
        if nombre in {"Ana", "Lucas", "Olivia", "Zoe"}:
            habilidades["ml"] = {"Ana": 5, "Lucas": 4, "Olivia": 3, "Zoe": 3}[nombre]
        principal = max(habilidades, key=habilidades.get)
        personas.append({
            "id": f"E{i:02d}", "nombre": nombre, "apellido": apellido,
            "rol": ROLES[principal],
            "horas_semanales": 30 if nombre == "Ana" else rnd.choice([20, 30, 40, 40]),
            "antiguedad_meses": rnd.randint(2, 5) if nombre in JUNIORS else rnd.randint(8, 96),
            "habilidades": habilidades,
        })
    return personas


def _proyectos(rnd: random.Random, semana: int) -> list[dict]:
    proyectos = []
    for i in range(1, 64):
        dur = rnd.randint(4, 12)
        # Los primeros 12 proyectos están activos en la semana simulada.
        inicio = rnd.randint(semana - dur + 1, semana) if i <= 12 else rnd.choice(
            [rnd.randint(1, max(1, semana - dur - 1)), rnd.randint(semana + 1, 48)])
        tipo = rnd.choice(TIPOS)
        habs = rnd.sample(HABILIDADES, rnd.randint(1, 3))
        if i in (2, 5, 9):
            habs = list(dict.fromkeys(["ml"] + habs))[:3]
        proyectos.append({
            "id": f"P{i:02d}", "nombre": f"{tipo} {i:02d}", "cliente": rnd.choice(CLIENTES),
            "semana_inicio": inicio, "duracion_semanas": dur,
            "critico": rnd.random() < 0.3 or i in (2, 7),
            "nivel_minimo": rnd.choice([2, 3]),
            "requerimientos": {h: rnd.choice([8, 10, 12, 16, 20]) for h in habs},
        })
    return proyectos


REGLAS_V1 = """---
documento: Política de asignación de equipos
version: 1
vigente: false
fecha: 2025-03-01
reemplaza: null
fuente: Gerencia de Proyectos
---
# Política de asignación de equipos (versión 1)

## R-01 Dedicación máxima
Ninguna persona puede tener asignadas más horas que su disponibilidad semanal declarada.

## R-02 Cantidad de proyectos simultáneos
Una persona puede participar como máximo en cuatro proyectos en una misma semana.

## R-03 Asignación mínima
Si una persona participa en un proyecto, debe dedicarle al menos dos horas semanales.

## R-04 Antigüedad en proyectos críticos
Las personas con menos de tres meses de antigüedad no pueden asignarse a proyectos críticos.

## R-05 Nivel mínimo de habilidad
Cada proyecto define un nivel mínimo de habilidad; solo pueden cubrirlo personas con ese nivel o superior.
"""

REGLAS_V2 = """---
documento: Política de asignación de equipos
version: 2
vigente: true
fecha: 2026-02-15
reemplaza: Política de asignación de equipos v1
fuente: Gerencia de Proyectos
---
# Política de asignación de equipos (versión 2)

## R-01 Dedicación máxima
Ninguna persona puede tener asignadas más horas que su disponibilidad semanal declarada. Cuando la
disponibilidad baja, las horas excedentes deben reasignarse a otras personas habilitadas.

## R-02 Cantidad de proyectos simultáneos
Una persona puede participar como máximo en tres proyectos en una misma semana, para limitar el costo
del cambio de contexto.

## R-03 Asignación mínima
Si una persona participa en un proyecto, debe dedicarle al menos cuatro horas semanales.

## R-04 Antigüedad en proyectos críticos
Las personas con menos de seis meses de antigüedad no pueden asignarse a proyectos críticos. Esta regla
reemplaza el umbral de tres meses de la versión 1.

## R-05 Nivel mínimo de habilidad
Cada proyecto define un nivel mínimo de habilidad; solo pueden cubrirlo personas con ese nivel o superior.

## R-06 Continuidad
Ante un cambio de disponibilidad, se prioriza mantener las asignaciones existentes y mover la menor
cantidad posible de horas.

## R-07 Déficit de cobertura
Si una habilidad requerida no puede cubrirse, se informa el déficit en horas al gerente. No se permite
sobreasignar personas para cubrirlo.
"""

GUIA_CRITICOS = """---
documento: Guía de proyectos críticos
version: 1
vigente: true
fecha: 2026-01-10
reemplaza: null
fuente: Comité de Portafolio
---
# Guía de proyectos críticos

## G-01 Definición
Un proyecto es crítico cuando tiene compromisos contractuales con fecha fija o impacto regulatorio.

## G-02 Escalamiento
Si un proyecto crítico queda con déficit de cobertura, el gerente debe escalarlo al Comité de Portafolio
dentro de las 48 horas y proponer una alternativa (refuerzo externo o cambio de fecha).

## G-03 Experiencia previa
Para proyectos críticos se prefiere asignar personas que hayan participado en proyectos anteriores del
mismo tipo o del mismo cliente.
"""


def _escribir_md(carpeta: Path, nombre: str, contenido: str) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / nombre).write_text(contenido, encoding="utf-8")


def _perfil_md(p: dict) -> str:
    habs = ", ".join(f"{h} (nivel {n})" for h, n in sorted(p["habilidades"].items(), key=lambda x: -x[1]))
    return f"""---
documento: Perfil de {p['nombre']} {p['apellido']}
tipo: perfil
persona_id: {p['id']}
version: 1
vigente: true
fuente: Recursos Humanos
---
# Perfil de {p['nombre']} {p['apellido']}

## Resumen
{p['nombre']} {p['apellido']} trabaja como {p['rol'].lower()} con {p['antiguedad_meses']} meses de antigüedad
y una disponibilidad declarada de {p['horas_semanales']} horas semanales.

## Habilidades
{habs}.
"""


def _historial(rnd: random.Random, personas: list[dict]) -> list[tuple[str, str]]:
    docs = []
    for i in range(1, 21):
        tipo, cliente = rnd.choice(TIPOS), rnd.choice(CLIENTES)
        participantes = rnd.sample(personas, rnd.randint(2, 4))
        ids = [p["id"] for p in participantes]
        detalle = "; ".join(
            f"{p['nombre']} {p['apellido']} aportó {max(p['habilidades'], key=p['habilidades'].get)}"
            for p in participantes)
        resultado = rnd.choice(["se entregó en fecha", "se entregó con dos semanas de demora",
                                "superó los objetivos de calidad", "requirió refuerzo en la etapa final"])
        md = f"""---
documento: Proyecto anterior H{i:02d}
tipo: proyecto_anterior
proyecto_id: H{i:02d}
participantes: [{', '.join(ids)}]
version: 1
vigente: true
fecha: 2025-{rnd.randint(1, 12):02d}-01
fuente: PMO
---
# H{i:02d}: {tipo} para {cliente} (2025)

## Equipo y resultado
Participaron: {detalle}. El proyecto {resultado}.
"""
        docs.append((f"H{i:02d}.md", md))
    return docs


def generar() -> None:
    cfg = cargar_config()
    rnd = random.Random(SEMILLA)
    raw = cfg.ruta("datos_raw")
    semana = cfg.get_path("proyecto.semana_simulacion")

    personas = _personas(rnd)
    proyectos = _proyectos(rnd, semana)
    (raw / "personas.json").write_text(json.dumps(personas, ensure_ascii=False, indent=2), encoding="utf-8")
    (raw / "proyectos.json").write_text(json.dumps(proyectos, ensure_ascii=False, indent=2), encoding="utf-8")

    _escribir_md(raw / "reglas", "politica_asignacion_v1.md", REGLAS_V1)
    _escribir_md(raw / "reglas", "politica_asignacion_v2.md", REGLAS_V2)
    _escribir_md(raw / "reglas", "guia_proyectos_criticos.md", GUIA_CRITICOS)
    for p in personas:
        _escribir_md(raw / "perfiles", f"{p['id']}_{p['nombre'].lower()}.md", _perfil_md(p))
    for nombre, md in _historial(rnd, personas):
        _escribir_md(raw / "historial", nombre, md)

    # Plan vigente: la asignación óptima con la disponibilidad original.
    from asignacion.data.cargar import cargar_personas, cargar_proyectos_activos
    from asignacion.motor.solver import resolver
    from asignacion.schemas import Exclusion

    # El plan vigente cumple la política v2 (incluida R-04, que el motor no conoce).
    activos = cargar_proyectos_activos()
    excl = [Exclusion(persona_id=p.id, proyecto_id=j.id) for p in cargar_personas()
            for j in activos if j.critico and p.antiguedad_meses < 6]
    res = resolver(cargar_personas(), activos, base=None, exclusiones=excl)
    (raw / "asignacion_base.json").write_text(
        json.dumps([a.model_dump() for a in res.asignaciones], ensure_ascii=False, indent=2),
        encoding="utf-8")
    log.info("Datos generados: %d personas, %d proyectos (%d activos), plan base %s",
             len(personas), len(proyectos), len(cargar_proyectos_activos()), res.estado)


if __name__ == "__main__":
    generar()
