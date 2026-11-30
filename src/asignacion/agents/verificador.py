"""Agente verificador: recupera reglas y evidencia por RAG y contrasta el plan propuesto."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from asignacion.config import cargar_config
from asignacion.data.cargar import indice_personas, indice_proyectos
from asignacion.llm.cliente import ClienteLLM, ErrorLLM, uso_estimado
from asignacion.logging_utils import obtener_logger
from asignacion.prompts.prompts import VERIFICADOR
from asignacion.rag.retriever import Retriever
from asignacion.schemas import Correccion, ResultadoSimulacion, Verificacion
from asignacion.seguridad.guardrails import envolver_documentos, validar_correcciones

log = obtener_logger(__name__)
_NUMEROS = {"uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
            "nueve": 9, "doce": 12}
_MESES = re.compile(r"menos de (\w+) meses", re.IGNORECASE)


def hechos_del_plan(resultado: ResultadoSimulacion) -> list[dict]:
    """Datos estructurados (no generados por el LLM) de las asignaciones que cambiaron."""
    pers, proy = indice_personas(), indice_proyectos()
    hechos = []
    for c in resultado.cambios:
        if c.horas_despues == 0:
            continue
        p, j = pers[c.persona_id], proy[c.proyecto_id]
        hechos.append({"persona_id": p.id, "persona": f"{p.nombre} {p.apellido}",
                       "antiguedad_meses": p.antiguedad_meses, "proyecto_id": j.id, "proyecto": j.nombre,
                       "critico": j.critico, "horas_antes": c.horas_antes, "horas_despues": c.horas_despues})
    return hechos


def consultas_de_reglas(consulta: str, hechos: list[dict], resultado: ResultadoSimulacion) -> list[str]:
    """El verificador formula sus propias búsquedas a partir de las características del plan.

    Una consulta por aspecto (multi-query): concatenarlas en una sola diluye la señal y, con
    embeddings semánticos y cross-encoder, hacía que R-04 quedara fuera del top-k.
    """
    consultas = [consulta, "reasignación de horas por cambio de disponibilidad"]
    if any(h["critico"] for h in hechos):
        consultas.append("antigüedad de personas asignadas a proyectos críticos")
    if resultado.faltantes:
        consultas.append("déficit de cobertura de habilidades")
    return consultas


def recuperar_reglas(retriever: Retriever, consultas: list[str]) -> list[dict]:
    """Une los resultados de varias consultas sin duplicados, conservando el mejor puntaje."""
    k = max(2, cargar_config().get_path("rag.k_reglas") // 2)
    mejores: dict[str, dict] = {}
    for q in consultas:
        for c in retriever.buscar_reglas(q, k=k):
            if c["id"] not in mejores or c["score"] > mejores[c["id"]]["score"]:
                mejores[c["id"]] = c
    return sorted(mejores.values(), key=lambda c: c["score"], reverse=True)


def _verificar_determinista(hechos: list[dict], reglas: list[dict], resultado: ResultadoSimulacion) -> Verificacion:
    """Aplica las reglas recuperadas que tienen un umbral explícito. Si la regla no fue recuperada,
    no puede aplicarse: por eso la calidad del RAG impacta en la verificación."""
    correcciones, observaciones, citas = [], [], []
    for r in reglas:
        md = r["metadata"]
        if md.get("regla_id") == "R-04" and md.get("vigente"):
            m = _MESES.search(r["texto"])
            umbral = _NUMEROS.get(m.group(1).lower(), 6) if m else 6
            for h in hechos:
                if h["critico"] and h["antiguedad_meses"] < umbral:
                    # La regla aplica a todos los proyectos críticos, no solo al que se detectó.
                    correcciones.append(Correccion(accion="excluir_de_criticos", persona_id=h["persona_id"],
                                                   proyecto_id=h["proyecto_id"], regla_id="R-04"))
                    observaciones.append(f"{h['persona']} tiene {h['antiguedad_meses']} meses y quedó en "
                                         f"{h['proyecto_id']}, que es crítico (R-04 v{md.get('version')}).")
            citas.append(r["id"])
        if md.get("regla_id") in {"R-01", "R-06"} and md.get("vigente") and hechos:
            citas.append(r["id"])
        if md.get("regla_id") == "R-07" and resultado.faltantes:
            observaciones.append("Queda déficit de cobertura; corresponde informarlo al gerente (R-07).")
            citas.append(r["id"])
    return Verificacion(aprobado=not correcciones, observaciones=observaciones,
                        correcciones=correcciones, citas=list(dict.fromkeys(citas)))


def combinar(llm: Verificacion, determinista: Verificacion) -> Verificacion:
    """Verificación híbrida: el LLM razona sobre todas las reglas recuperadas y las reglas con umbral
    explícito se controlan además de forma determinista. Basta que una de las dos objete el plan.

    La primera evaluación con LLM mostró que el modelo pedía excluir a la persona solo del proyecto
    detectado; el motor la movía a otro proyecto crítico y el diálogo no convergía.
    """
    claves = {(c.accion, c.persona_id, c.proyecto_id) for c in llm.correcciones}
    extra = [c for c in determinista.correcciones if (c.accion, c.persona_id, c.proyecto_id) not in claves]
    return Verificacion(
        aprobado=llm.aprobado and determinista.aprobado,
        observaciones=list(dict.fromkeys(llm.observaciones + determinista.observaciones)),
        correcciones=llm.correcciones + extra,
        citas=list(dict.fromkeys(llm.citas + determinista.citas)))


def verificar(consulta: str, resultado: ResultadoSimulacion, retriever: Retriever,
              llm: ClienteLLM) -> tuple[Verificacion, list[dict], dict]:
    cfg = cargar_config()
    hechos = hechos_del_plan(resultado)
    consultas = consultas_de_reglas(consulta, hechos, resultado)
    reglas = recuperar_reglas(retriever, consultas)
    evidencia = retriever.buscar_evidencia(" ".join(consultas), sorted({h["persona_id"] for h in hechos}))
    chunks = reglas + evidencia
    contexto = envolver_documentos(chunks, cfg.get_path("rag.max_caracteres_contexto"))
    usuario = (f"Plan propuesto (cambios respecto del plan vigente):\n{json.dumps(hechos, ensure_ascii=False)}\n"
               f"Déficit: {json.dumps([f.model_dump() for f in resultado.faltantes])}\n\n{contexto}")

    if llm.es_mock:
        ver = _verificar_determinista(hechos, reglas, resultado)
        uso = uso_estimado("grande", VERIFICADOR, usuario, ver.model_dump_json())
    else:
        try:
            datos, uso = llm.completar(VERIFICADOR, usuario, tamano="grande")
            ver = combinar(Verificacion.model_validate(datos), _verificar_determinista(hechos, reglas, resultado))
        except (ErrorLLM, ValidationError) as e:
            log.warning("Verificación con LLM falló, uso la verificación determinista: %s", e)
            ver = _verificar_determinista(hechos, reglas, resultado)
            uso = {"modelo": "fallback", "tokens_entrada": 0, "tokens_salida": 0, "costo_usd": 0.0}

    # Validación de la salida del agente: correcciones sobre pares reales y citas existentes.
    asignados = {(h["persona_id"], h["proyecto_id"]) for h in hechos}
    ver.correcciones = validar_correcciones(ver.correcciones, asignados)
    ids = {c["id"] for c in chunks}
    ver.citas = [c for c in ver.citas if c in ids]
    ver.aprobado = ver.aprobado and not ver.correcciones
    return ver, chunks, uso
