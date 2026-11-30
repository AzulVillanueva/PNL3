"""API REST (FastAPI) que expone el asistente multiagente.

Seguridad: autenticación por clave (X-API-Key), rate limiting por cliente, validación de entrada,
endpoint de administración separado y registro de auditoría de cada solicitud.
"""

from __future__ import annotations

import hmac
import os
import time
import uuid
from functools import lru_cache

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from asignacion import __version__
from asignacion.agents.grafo import construir_grafo
from asignacion.config import cargar_config
from asignacion.logging_utils import obtener_logger
from asignacion.seguridad.auditoria import registrar
from asignacion.seguridad.rate_limit import RateLimiter

log = obtener_logger(__name__)
cfg = cargar_config()
app = FastAPI(title="Asistente de asignación de equipos", version=__version__,
              description="Simula el impacto de cambios de disponibilidad con agentes, RAG y CP-SAT.")
limitador = RateLimiter(cfg.get_path("seguridad.rate_limit_por_minuto"))


class Consulta(BaseModel):
    consulta: str = Field(..., min_length=3, max_length=cfg.get_path("seguridad.max_largo_consulta"),
                          examples=["Si Ana pasa de 30 a 15 horas esta semana, ¿podemos cubrir los proyectos?"])


class Respuesta(BaseModel):
    id: str
    respuesta: str
    bloqueada: bool
    factible: bool | None
    cambios: list[dict]
    faltantes: list[dict]
    citas: list[dict]
    iteraciones: int
    metricas: dict


@lru_cache(maxsize=1)
def obtener_grafo():
    return construir_grafo()


def _claves(variable: str) -> list[str]:
    return [c.strip() for c in os.getenv(variable, "").split(",") if c.strip()]


def autenticar(x_api_key: str = Header(default="")) -> str:
    if not any(hmac.compare_digest(x_api_key, c) for c in _claves("API_KEYS")):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clave de API inválida")
    if not limitador.permitir(x_api_key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiadas solicitudes")
    return x_api_key


def autenticar_admin(x_api_key: str = Header(default="")) -> str:
    admin = os.getenv("ADMIN_API_KEY", "")
    if not admin or not hmac.compare_digest(x_api_key, admin):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Requiere clave de administración")
    return x_api_key


@app.get("/salud")
def salud() -> dict:
    return {"estado": "ok", "version": __version__, "proveedor_llm": cfg.get_path("llm.proveedor")}


@app.post("/simular", response_model=Respuesta)
def simular(cuerpo: Consulta, clave: str = Depends(autenticar)) -> Respuesta:
    rid, t0 = uuid.uuid4().hex[:12], time.perf_counter()
    try:
        estado = obtener_grafo().invoke({"consulta": cuerpo.consulta})
    except Exception:
        log.exception("Error procesando la solicitud %s", rid)
        registrar("error", cuerpo.consulta, clave, id=rid)
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Error interno (id {rid})") from None
    res = estado.get("resultado")
    uso = estado.get("uso", [])
    metricas = {
        "latencia_s": round(time.perf_counter() - t0, 3), "tiempos_por_nodo": estado.get("tiempos", {}),
        "tokens_entrada": sum(u.get("tokens_entrada", 0) for u in uso),
        "tokens_salida": sum(u.get("tokens_salida", 0) for u in uso),
        "costo_usd": round(sum(u.get("costo_usd", 0) for u in uso), 6),
        "modelos": [u.get("modelo") for u in uso], "latencia_rag_s": estado.get("latencia_rag_s"),
        "redundancias_evitadas": estado.get("redundancias_evitadas", 0),
    }
    registrar("simulacion", cuerpo.consulta, clave, id=rid, bloqueada=estado.get("bloqueado", False),
              motivos=estado.get("motivos", []), factible=res.factible if res else None,
              iteraciones=estado.get("iteraciones", 0), **{k: metricas[k] for k in
                                                          ("latencia_s", "tokens_entrada", "tokens_salida", "costo_usd")})
    return Respuesta(
        id=rid, respuesta=estado.get("respuesta", ""), bloqueada=estado.get("bloqueado", False),
        factible=res.factible if res else None,
        cambios=[c.model_dump() for c in res.cambios] if res else [],
        faltantes=[f.model_dump() for f in res.faltantes] if res else [],
        citas=estado.get("citas", []), iteraciones=estado.get("iteraciones", 0), metricas=metricas)


@app.post("/admin/reindexar")
def reindexar(_: str = Depends(autenticar_admin)) -> dict:
    from asignacion.rag.ingesta import ingestar

    resumen = ingestar()
    obtener_grafo.cache_clear()
    registrar("reindexacion", chunks=resumen["chunks"], cuarentena=len(resumen["cuarentena"]))
    return resumen
