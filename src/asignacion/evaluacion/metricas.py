"""Métricas de evaluación de RAG, agentes y modelo."""

from __future__ import annotations

import numpy as np


def precision_at_k(recuperados: list[str], relevantes: set[str], k: int) -> float:
    top = recuperados[:k]
    return sum(1 for r in top if r in relevantes) / k if k else 0.0


def recall_at_k(recuperados: list[str], relevantes: set[str], k: int) -> float:
    return len(set(recuperados[:k]) & relevantes) / len(relevantes) if relevantes else 0.0


def mrr(recuperados: list[str], relevantes: set[str]) -> float:
    for i, r in enumerate(recuperados, start=1):
        if r in relevantes:
            return 1 / i
    return 0.0


def percentil(valores: list[float], p: float) -> float:
    return float(np.percentile(valores, p)) if valores else 0.0


def similitud_coseno(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    return float(a @ b / (na * nb)) if na and nb else 0.0


def calidad_dialogo(historial: list[dict], redundancias: int = 0) -> dict:
    """Calidad del diálogo planificador-verificador en una consulta.

    convergencia     el diálogo termina con el plan aprobado dentro del tope de iteraciones
    efectividad      proporción de correcciones que no vuelven a aparecer en la ronda siguiente
    fundamentacion   proporción de correcciones cuya regla fue citada (recuperada por RAG)
    no_redundancia   1 - correcciones repetidas / correcciones totales
    calidad          promedio de las métricas aplicables
    """
    if not historial:
        return {}
    convergencia = float(historial[-1]["aprobado"])
    pares = [{(c["persona_id"], c["regla_id"]) for c in r["correcciones"]} for r in historial]
    total = sum(len(p) for p in pares)
    if total == 0:
        return {"convergencia": convergencia, "calidad": convergencia}
    rondas = [(pares[i], pares[i + 1]) for i in range(len(pares) - 1) if pares[i]]
    efectividad = (sum(1 - len(a & b) / len(a) for a, b in rondas) / len(rondas)) if rondas else 0.0
    fundadas = sum(1 for r in historial for c in r["correcciones"] if c["regla_id"] in r["reglas_citadas"])
    fundamentacion = fundadas / total
    no_redundancia = 1 - redundancias / (total + redundancias)
    calidad = (convergencia + efectividad + fundamentacion + no_redundancia) / 4
    return {"convergencia": convergencia, "efectividad": efectividad, "fundamentacion": fundamentacion,
            "no_redundancia": no_redundancia, "calidad": calidad}
