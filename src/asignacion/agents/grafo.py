"""Orquestación con LangGraph: flujo entre el planificador, el motor, el verificador y la respuesta.

    entrada ──► interpretar ──► simular ──► verificar ──┬──► responder ──► salida
       │            │              ▲                    │
       │            │              └──── corregir ◄─────┘ (si hay correcciones y quedan iteraciones)
       └────────────┴──────────────────────────────────────► salida (consulta bloqueada / no entendida)
"""

from __future__ import annotations

import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from asignacion.agents import planificador, verificador
from asignacion.config import cargar_config
from asignacion.data.cargar import cargar_proyectos_activos, indice_personas, indice_proyectos
from asignacion.llm.cliente import ClienteLLM, ErrorLLM, uso_estimado
from asignacion.logging_utils import obtener_logger
from asignacion.prompts.prompts import RESPUESTA
from asignacion.rag.retriever import Retriever
from asignacion.schemas import Exclusion
from asignacion.seguridad.guardrails import validar_entrada, validar_mensaje, validar_salida

log = obtener_logger(__name__)


class Estado(TypedDict, total=False):
    consulta: str
    bloqueado: bool
    motivos: list[str]
    interpretacion: Any
    exclusiones: list[Exclusion]
    resultado: Any
    verificacion: Any
    chunks: list[dict]
    iteraciones: int
    redundancias_evitadas: int
    mensajes: list[dict]
    respuesta: str
    citas: list[dict]
    uso: list[dict]
    tiempos: dict[str, float]
    latencia_rag_s: float
    observaciones: list[str]
    historial_verificaciones: list[dict]


def _cronometrar(nombre: str, estado: Estado, t0: float) -> dict:
    tiempos = dict(estado.get("tiempos", {}))
    tiempos[nombre] = round(tiempos.get(nombre, 0) + time.perf_counter() - t0, 3)
    return tiempos


def construir_grafo(llm: ClienteLLM | None = None, retriever: Retriever | None = None):
    cfg = cargar_config()
    llm = llm or ClienteLLM(cfg)
    retriever = retriever or Retriever(cfg)
    max_iter = cfg.get_path("agentes.max_iteraciones_correccion")

    def entrada(estado: Estado) -> Estado:
        control = validar_entrada(estado["consulta"])
        return {"consulta": control.texto, "bloqueado": not control.permitido, "motivos": control.motivos,
                "iteraciones": 0, "redundancias_evitadas": 0, "exclusiones": [], "mensajes": [],
                "uso": [], "tiempos": {}, "chunks": [], "citas": [], "observaciones": [], "historial_verificaciones": []}

    def interpretar(estado: Estado) -> Estado:
        t0 = time.perf_counter()
        interp, uso = planificador.interpretar(estado["consulta"], llm)
        return {"interpretacion": interp, "uso": estado["uso"] + [{"nodo": "interpretar", **uso}],
                "tiempos": _cronometrar("interpretar", estado, t0)}

    def simular(estado: Estado) -> Estado:
        t0 = time.perf_counter()
        res = planificador.invocar_herramienta(
            "simular_asignacion", cambios=[c.model_dump() for c in estado["interpretacion"].cambios],
            exclusiones=[e.model_dump() for e in estado["exclusiones"]])
        msg = validar_mensaje({"de": "planificador", "para": "verificador", "tipo": "resultado",
                               "contenido": {"factible": res.factible, "cambios": len(res.cambios),
                                             "faltantes": len(res.faltantes)}})
        return {"resultado": res, "mensajes": estado["mensajes"] + [msg.model_dump()],
                "tiempos": _cronometrar("simular", estado, t0)}

    def verificar(estado: Estado) -> Estado:
        t0 = time.perf_counter()
        ver, chunks, uso = verificador.verificar(estado["consulta"], estado["resultado"], retriever, llm)
        tipo = "aprobacion" if ver.aprobado else "correccion"
        msg = validar_mensaje({"de": "verificador", "para": "planificador", "tipo": tipo,
                               "contenido": {"correcciones": [c.model_dump() for c in ver.correcciones],
                                             "observaciones": ver.observaciones}})
        por_id = {c["id"]: c for c in chunks}
        ronda = {"aprobado": ver.aprobado,
                 "correcciones": [{"persona_id": c.persona_id, "regla_id": c.regla_id} for c in ver.correcciones],
                 "reglas_citadas": sorted({por_id[i]["metadata"].get("regla_id") for i in ver.citas
                                           if i in por_id and por_id[i]["metadata"].get("regla_id")})}
        vistos = {c["id"] for c in estado["chunks"]}
        return {"verificacion": ver, "chunks": estado["chunks"] + [c for c in chunks if c["id"] not in vistos],
                "mensajes": estado["mensajes"] + [msg.model_dump()],
                "observaciones": list(dict.fromkeys(estado["observaciones"] + ver.observaciones)),
                "historial_verificaciones": estado["historial_verificaciones"] + [ronda],
                "uso": estado["uso"] + [{"nodo": "verificar", **uso}],
                "latencia_rag_s": round(retriever.ultima_latencia_s, 4),
                "tiempos": _cronometrar("verificar", estado, t0)}

    def corregir(estado: Estado) -> Estado:
        actuales = {(e.persona_id, e.proyecto_id) for e in estado["exclusiones"]}
        nuevas, redundantes = [], 0
        criticos = [j.id for j in cargar_proyectos_activos() if j.critico]
        for c in estado["verificacion"].correcciones:
            proyectos = criticos if c.accion == "excluir_de_criticos" else [c.proyecto_id]
            for pid in proyectos:
                if (c.persona_id, pid) in actuales:
                    redundantes += 1  # el verificador repitió una corrección ya aplicada
                    continue
                actuales.add((c.persona_id, pid))
                nuevas.append(Exclusion(persona_id=c.persona_id, proyecto_id=pid, motivo=c.regla_id))
        return {"exclusiones": estado["exclusiones"] + nuevas, "iteraciones": estado["iteraciones"] + 1,
                "redundancias_evitadas": estado["redundancias_evitadas"] + redundantes}

    def responder(estado: Estado) -> Estado:
        t0 = time.perf_counter()
        texto, uso = _redactar(estado, llm)
        ids = {c["id"] for c in estado["chunks"]}
        citas_ids = estado["verificacion"].citas if estado.get("verificacion") else []
        control = validar_salida(texto, ids, citas_ids)
        if control.motivos:
            log.warning("Salida ajustada: %s", control.motivos)
        por_id = {c["id"]: c for c in estado["chunks"]}
        citas = [{"id": i, "documento": por_id[i]["metadata"].get("documento"),
                  "seccion": por_id[i]["metadata"].get("seccion"),
                  "version": por_id[i]["metadata"].get("version")} for i in citas_ids if i in por_id]
        return {"respuesta": control.texto, "citas": citas, "uso": estado["uso"] + [{"nodo": "responder", **uso}],
                "tiempos": _cronometrar("responder", estado, t0)}

    def salida(estado: Estado) -> Estado:
        if estado.get("bloqueado"):
            return {"respuesta": "No puedo procesar esta consulta: " + "; ".join(estado["motivos"]) + "."}
        return {}

    def tras_entrada(estado: Estado) -> str:
        return "salida" if estado["bloqueado"] else "interpretar"

    def tras_interpretar(estado: Estado) -> str:
        return "simular" if estado["interpretacion"].entendida and estado["interpretacion"].cambios else "responder"

    def tras_verificar(estado: Estado) -> str:
        ver = estado["verificacion"]
        if not ver.aprobado and ver.correcciones and estado["iteraciones"] < max_iter:
            return "corregir"
        return "responder"

    g = StateGraph(Estado)
    for nombre, fn in [("entrada", entrada), ("interpretar", interpretar), ("simular", simular),
                       ("verificar", verificar), ("corregir", corregir), ("responder", responder),
                       ("salida", salida)]:
        g.add_node(nombre, fn)
    g.set_entry_point("entrada")
    g.add_conditional_edges("entrada", tras_entrada, {"salida": "salida", "interpretar": "interpretar"})
    g.add_conditional_edges("interpretar", tras_interpretar, {"simular": "simular", "responder": "responder"})
    g.add_edge("simular", "verificar")
    g.add_conditional_edges("verificar", tras_verificar, {"corregir": "corregir", "responder": "responder"})
    g.add_edge("corregir", "simular")
    g.add_edge("responder", "salida")
    g.add_edge("salida", END)
    return g.compile()


# --- Redacción de la respuesta ------------------------------------------------------------------
def _nombre(pid: str) -> str:
    p = indice_personas()[pid]
    return f"{p.nombre} {p.apellido}"


def _etiqueta(chunk: dict) -> str:
    md = chunk["metadata"]
    return f"[{md.get('regla_id') or md.get('documento')} v{md.get('version', 1)}]"


def _redactar_determinista(estado: Estado) -> str:
    interp = estado["interpretacion"]
    if not interp.cambios:
        return interp.motivo or "No identifiqué un cambio de disponibilidad para simular."
    pers, proy = indice_personas(), indice_proyectos()
    res, ver = estado["resultado"], estado["verificacion"]
    disp = ", ".join(f"{_nombre(c.persona_id)}: {pers[c.persona_id].horas_semanales} → {c.horas_nuevas} h"
                     for c in interp.cambios)
    lineas = [f"Con la disponibilidad propuesta ({disp}), el plan "
              + ("es factible: todos los proyectos activos quedan cubiertos." if res.factible
                 else "no es factible: queda déficit de cobertura.")]
    if res.cambios:
        lineas.append("Cambios en la asignación:")
        lineas += [f"- {_nombre(c.persona_id)} en {c.proyecto_id} ({proy[c.proyecto_id].nombre}): "
                   f"{c.horas_antes} → {c.horas_despues} h" for c in res.cambios]
    if res.faltantes:
        lineas.append("Déficit:")
        lineas += [f"- {f.proyecto_id}, {f.habilidad}: faltan {f.horas} h" for f in res.faltantes]
    if estado["exclusiones"]:
        por_id = {c["id"]: c for c in estado["chunks"]}
        r04 = next((_etiqueta(por_id[i]) for i in ver.citas if por_id[i]["metadata"].get("regla_id") == "R-04"), "")
        excluidas: dict[str, list[str]] = {}
        for e in estado["exclusiones"]:
            excluidas.setdefault(e.persona_id, []).append(e.proyecto_id)
        lineas.append("Correcciones del verificador:")
        lineas += [f"- {o}" for o in estado["observaciones"] if "R-04" in o]
        lineas += [f"- Se excluyó a {_nombre(p)} de los proyectos críticos ({', '.join(js)}) {r04}".rstrip()
                   for p, js in excluidas.items()]
    if not ver.aprobado:
        lineas.append("Atención: quedan observaciones sin resolver tras el máximo de iteraciones:")
        lineas += [f"- {o}" for o in ver.observaciones]
    else:
        lineas += [f"- {o}" for o in ver.observaciones if "R-07" in o]
    return "\n".join(lineas)


def _redactar(estado: Estado, llm: ClienteLLM) -> tuple[str, dict]:
    base = _redactar_determinista(estado)
    if llm.es_mock or not estado["interpretacion"].cambios:
        return base, uso_estimado("chico", RESPUESTA, base, base)
    por_id = {c["id"]: c for c in estado["chunks"]}
    citadas = [por_id[i] for i in estado["verificacion"].citas if i in por_id]
    contexto = "\n".join(f"<documento id=\"{c['id']}\">{_etiqueta(c)} {c['texto']}</documento>" for c in citadas)
    try:
        texto, uso = llm.completar(RESPUESTA, f"Hechos verificados:\n{base}\n\n{contexto}",
                                   tamano="chico", json_salida=False)
        return str(texto), uso
    except ErrorLLM as e:
        log.warning("Redacción con LLM falló, uso la plantilla: %s", e)
        return base, uso_estimado("chico", RESPUESTA, base, base)


def ejecutar(consulta: str, grafo=None) -> Estado:
    grafo = grafo or construir_grafo()
    return grafo.invoke({"consulta": consulta})
