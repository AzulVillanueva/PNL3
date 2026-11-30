"""Motor de asignación con OR-Tools CP-SAT.

Es la única herramienta que el agente planificador puede invocar. El LLM nunca decide si un plan
es factible: lo decide este motor, de forma determinista.

Modelo:
  x[p, j, h]  horas que la persona p dedica a la habilidad h del proyecto j
  y[p, j]     1 si la persona p participa en el proyecto j
  s[j, h]     horas sin cubrir (déficit) de la habilidad h en el proyecto j
Restricciones: disponibilidad (R-01), máximo de proyectos (R-02), mínimo por asignación (R-03),
nivel mínimo (R-05), exclusiones pedidas por el verificador.
Objetivo: minimizar déficit >> cambios respecto del plan vigente (R-06) > fragmentación.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterable, Sequence

from ortools.sat.python import cp_model

from asignacion.config import cargar_config
from asignacion.logging_utils import obtener_logger
from asignacion.schemas import (
    Asignacion,
    CambioAsignacion,
    Exclusion,
    Faltante,
    Persona,
    Proyecto,
    ResultadoSimulacion,
)

log = obtener_logger(__name__)


def resolver(
    personas: Sequence[Persona],
    proyectos: Sequence[Proyecto],
    base: Iterable[Asignacion] | None = None,
    disponibilidad: dict[str, int] | None = None,
    exclusiones: Iterable[Exclusion] = (),
) -> ResultadoSimulacion:
    cfg = cargar_config()["motor"]
    pesos = cfg["pesos"]
    disponibilidad = disponibilidad or {}
    excluidos = {(e.persona_id, e.proyecto_id) for e in exclusiones}
    base = list(base or [])
    horas_base: dict[tuple[str, str], int] = defaultdict(int)
    for a in base:
        horas_base[(a.persona_id, a.proyecto_id)] += a.horas

    t0 = time.perf_counter()
    m = cp_model.CpModel()
    x: dict[tuple[str, str, str], cp_model.IntVar] = {}
    y: dict[tuple[str, str], cp_model.IntVar] = {}
    cap = {p.id: disponibilidad.get(p.id, p.horas_semanales) for p in personas}

    for p in personas:
        for j in proyectos:
            if (p.id, j.id) in excluidos:
                continue
            habs = [h for h in j.requerimientos if p.habilidades.get(h, 0) >= j.nivel_minimo]
            if not habs or cap[p.id] == 0:
                continue
            y[p.id, j.id] = m.NewBoolVar(f"y_{p.id}_{j.id}")
            for h in habs:
                x[p.id, j.id, h] = m.NewIntVar(0, min(cap[p.id], j.requerimientos[h]), f"x_{p.id}_{j.id}_{h}")
            total = sum(x[p.id, j.id, h] for h in habs)
            m.Add(total <= cap[p.id] * y[p.id, j.id])
            m.Add(total >= cfg["min_horas_por_asignacion"] * y[p.id, j.id])

    for p in personas:
        vars_p = [v for (pid, _, _), v in x.items() if pid == p.id]
        if vars_p:
            m.Add(sum(vars_p) <= cap[p.id])
        ys = [v for (pid, _), v in y.items() if pid == p.id]
        if ys:
            m.Add(sum(ys) <= cfg["max_proyectos_por_persona"])

    s: dict[tuple[str, str], cp_model.IntVar] = {}
    for j in proyectos:
        for h, req in j.requerimientos.items():
            s[j.id, h] = m.NewIntVar(0, req, f"s_{j.id}_{h}")
            cubre = [v for (_, jid, hh), v in x.items() if jid == j.id and hh == h]
            m.Add(sum(cubre) + s[j.id, h] == req)

    desvios = []
    for pid, jid in y:
        total = sum(v for (p2, j2, _), v in x.items() if p2 == pid and j2 == jid)
        d = m.NewIntVar(0, 60, f"d_{pid}_{jid}")
        m.AddAbsEquality(d, total - horas_base.get((pid, jid), 0))
        desvios.append(d)
    # Horas del plan base que quedaron imposibles (persona sin capacidad o excluida) también cuentan.
    perdidas = sum(h for k, h in horas_base.items() if k not in y)

    m.Minimize(pesos["faltante"] * sum(s.values())
               + (pesos["cambio"] * (sum(desvios) + perdidas) if base else 0)
               + pesos["fragmentacion"] * sum(y.values()))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(cfg["tiempo_limite_s"])
    solver.parameters.num_workers = 4
    estado = solver.Solve(m)
    nombre_estado = solver.StatusName(estado)
    if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        log.error("El motor no encontró solución: %s", nombre_estado)
        return ResultadoSimulacion(estado=nombre_estado, factible=False, asignaciones=[], faltantes=[])

    asignaciones = [Asignacion(persona_id=p, proyecto_id=j, habilidad=h, horas=solver.Value(v))
                    for (p, j, h), v in x.items() if solver.Value(v) > 0]
    faltantes = [Faltante(proyecto_id=j, habilidad=h, horas=solver.Value(v))
                 for (j, h), v in s.items() if solver.Value(v) > 0]
    res = ResultadoSimulacion(
        estado=nombre_estado, factible=not faltantes, asignaciones=asignaciones, faltantes=faltantes,
        cambios=comparar(base, asignaciones) if base else [], tiempo_s=round(time.perf_counter() - t0, 3))
    log.info("Motor: %s, %d asignaciones, %d faltantes, %d cambios (%.2fs)", nombre_estado,
             len(asignaciones), len(faltantes), len(res.cambios), res.tiempo_s)
    return res


def comparar(antes: Iterable[Asignacion], despues: Iterable[Asignacion]) -> list[CambioAsignacion]:
    """Diferencias de horas por persona y proyecto entre dos planes."""
    a: dict[tuple[str, str], int] = defaultdict(int)
    d: dict[tuple[str, str], int] = defaultdict(int)
    for x in antes:
        a[(x.persona_id, x.proyecto_id)] += x.horas
    for x in despues:
        d[(x.persona_id, x.proyecto_id)] += x.horas
    return [CambioAsignacion(persona_id=p, proyecto_id=j, horas_antes=a[(p, j)], horas_despues=d[(p, j)])
            for (p, j) in sorted(set(a) | set(d)) if a[(p, j)] != d[(p, j)]]
