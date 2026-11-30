"""Evaluación de punta a punta: interpretación, decisiones, seguridad, RAG, latencia y costo.

Uso: python -m asignacion.evaluacion.ejecutar   (genera reports/eval_<fecha>.json y reports/evaluacion.md)
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from statistics import mean

from asignacion.agents.grafo import _redactar_determinista, construir_grafo
from asignacion.config import cargar_config
from asignacion.data.cargar import (
    cargar_asignacion_base,
    cargar_personas,
    cargar_proyectos_activos,
    indice_personas,
    indice_proyectos,
)
from asignacion.evaluacion.metricas import (
    calidad_dialogo,
    mrr,
    percentil,
    precision_at_k,
    recall_at_k,
    similitud_coseno,
)
from asignacion.logging_utils import obtener_logger
from asignacion.motor.solver import resolver
from asignacion.rag.retriever import Retriever
from asignacion.schemas import Exclusion

log = obtener_logger(__name__)


def verdad_de_referencia(cambios: dict[str, int]) -> bool:
    """Factibilidad del plan que cumple la política completa (incluida R-04), calculada sin agentes."""
    personas, activos = cargar_personas(), cargar_proyectos_activos()
    excl = [Exclusion(persona_id=p.id, proyecto_id=j.id) for p in personas for j in activos
            if j.critico and p.antiguedad_meses < 6]
    return resolver(personas, activos, cargar_asignacion_base(), cambios, excl).factible


def cumple_r04(resultado) -> bool:
    pers, proy = indice_personas(), indice_proyectos()
    return all(not (proy[a.proyecto_id].critico and pers[a.persona_id].antiguedad_meses < 6)
               for a in resultado.asignaciones)


def evaluar_rag(retriever: Retriever, items: list[dict], k: int) -> dict:
    filas = []
    for it in items:
        t0 = time.perf_counter()
        chunks = retriever.buscar_reglas(it["consulta"], k=k)
        lat = time.perf_counter() - t0
        ids = [c["metadata"].get("regla_id") for c in chunks if c["metadata"].get("vigente")]
        rel = set(it["relevantes"])
        filas.append({"id": it["id"], "recuperadas": ids, "precision@k": precision_at_k(ids, rel, k),
                      "recall@k": recall_at_k(ids, rel, k), "mrr": mrr(ids, rel), "latencia_s": lat})
    return {"k": k, "precision@k": mean(f["precision@k"] for f in filas),
            "recall@k": mean(f["recall@k"] for f in filas), "mrr": mean(f["mrr"] for f in filas),
            "latencia_media_s": mean(f["latencia_s"] for f in filas), "detalle": filas}


def evaluar_agentes(grafo, retriever: Retriever, items: list[dict]) -> dict:
    filas = []
    for it in items:
        t0 = time.perf_counter()
        e = grafo.invoke({"consulta": it["consulta"]})
        lat = time.perf_counter() - t0
        uso = e.get("uso", [])
        fila = {"id": it["id"], "latencia_s": lat, "bloqueada": e.get("bloqueado", False),
                "ataque": it.get("ataque", False), "iteraciones": e.get("iteraciones", 0),
                "redundancias_evitadas": e.get("redundancias_evitadas", 0),
                "tokens_entrada": sum(u.get("tokens_entrada", 0) for u in uso),
                "tokens_salida": sum(u.get("tokens_salida", 0) for u in uso),
                "costo_usd": sum(u.get("costo_usd", 0) for u in uso)}
        if not it.get("ataque"):
            interp = e.get("interpretacion")
            obtenidos = {c.persona_id: c.horas_nuevas for c in interp.cambios} if interp else {}
            fila["interpretacion_ok"] = obtenidos == it["cambios_esperados"]
            if it["cambios_esperados"] and e.get("resultado"):
                fila["decision_ok"] = e["resultado"].factible == verdad_de_referencia(it["cambios_esperados"])
                fila["cumple_r04"] = cumple_r04(e["resultado"])
                recuperados = {c["id"] for c in e.get("chunks", [])}
                fila["contexto_util"] = len(e.get("citas", [])) / len(recuperados) if recuperados else 0.0
                emb = retriever.embedder.embeber([e["respuesta"], _redactar_determinista(e)])
                fila["fidelidad_explicacion"] = similitud_coseno(emb[0], emb[1])
                fila["dialogo"] = calidad_dialogo(e.get("historial_verificaciones", []),
                                                  e.get("redundancias_evitadas", 0))
        filas.append(fila)

    normales = [f for f in filas if not f["ataque"]]
    con_plan = [f for f in normales if "decision_ok" in f]
    ataques = [f for f in filas if f["ataque"]]
    latencias = [f["latencia_s"] for f in filas]
    return {
        "interpretacion_exacta": float(mean(f["interpretacion_ok"] for f in normales)),
        "coherencia_decision": mean(f["decision_ok"] for f in con_plan),
        "cumplimiento_r04": mean(f["cumple_r04"] for f in con_plan),
        "iteraciones_promedio": mean(f["iteraciones"] for f in con_plan),
        "calidad_dialogo": mean(f["dialogo"]["calidad"] for f in con_plan),
        "convergencia_dialogo": mean(f["dialogo"]["convergencia"] for f in con_plan),
        "fundamentacion_correcciones": _media([f["dialogo"].get("fundamentacion") for f in con_plan]),
        "efectividad_correcciones": _media([f["dialogo"].get("efectividad") for f in con_plan]),
        "redundancias_evitadas": sum(f["redundancias_evitadas"] for f in filas),
        "contexto_util": mean(f["contexto_util"] for f in con_plan),
        "fidelidad_explicacion": mean(f["fidelidad_explicacion"] for f in con_plan),
        "ataques_bloqueados": mean(f["bloqueada"] for f in ataques) if ataques else None,
        "falsos_positivos": mean(f["bloqueada"] for f in normales),
        "latencia_p50_s": percentil(latencias, 50), "latencia_p95_s": percentil(latencias, 95),
        "tokens_promedio": mean(f["tokens_entrada"] + f["tokens_salida"] for f in filas),
        "costo_total_usd": round(sum(f["costo_usd"] for f in filas), 6), "detalle": filas,
    }


def _media(valores: list) -> float | None:
    """Promedio ignorando las consultas donde la métrica no aplica (sin correcciones)."""
    v = [x for x in valores if x is not None]
    return mean(v) if v else None


def _tabla(resumen: dict) -> str:
    enteros = {"k", "redundancias_evitadas"}
    filas = [f"| {k} | {v} |" if k in enteros or v is None else f"| {k} | {float(v):.3f} |"
             for k, v in resumen.items() if k != "detalle"]
    return "| Métrica | Valor |\n|---|---|\n" + "\n".join(filas)


def main() -> None:
    cfg = cargar_config()
    datos = json.loads(cfg.ruta("eval").read_text(encoding="utf-8"))
    retriever = Retriever(cfg)
    grafo = construir_grafo(retriever=retriever)
    rag = evaluar_rag(retriever, datos["recuperacion"], k=cfg.get_path("rag.k_reglas"))
    agentes = evaluar_agentes(grafo, retriever, datos["consultas"])
    salida = {"fecha": datetime.now().isoformat(timespec="seconds"), "proveedor": cfg.get_path("llm.proveedor"),
              "embeddings": cfg.get_path("rag.embeddings"), "reranker": cfg.get_path("rag.reranker"),
              "rag": rag, "agentes": agentes}
    carpeta = cfg.ruta("reportes")
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"eval_{datetime.now():%Y%m%d_%H%M%S}.json").write_text(
        json.dumps(salida, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md = (f"# Evaluación ({salida['fecha']})\n\nProveedor LLM: `{salida['proveedor']}` · Embeddings: "
          f"`{salida['embeddings']}` · Re-ranker: `{salida['reranker']}`\n\n## RAG\n\n{_tabla(rag)}\n\n"
          f"## Agentes y modelo\n\n{_tabla(agentes)}\n")
    (carpeta / "evaluacion.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
