"""Recuperación semántica con filtros por metadatos, re-ranking y recuperación relacionada.

Usos de metadatos implementados (según las opciones sugeridas por la cátedra):
  1. Filtrado: reglas vigentes; evidencia de las personas involucradas.
  2. Contexto del LLM: documento, sección y versión viajan con cada chunk para citar.
  3. Recuperación relacionada: si una regla vigente reemplaza a otra, se trae la versión anterior.
  4. Re-ranking: relevancia semántica + señal léxica/cross-encoder + atributos (vigencia, versión).
  5. Embeddings enriquecidos: ver features.chunking.texto_para_embedding.
"""

from __future__ import annotations

import re
import time

from asignacion.config import Config, cargar_config
from asignacion.logging_utils import obtener_logger
from asignacion.rag.embeddings import crear_embedder
from asignacion.rag.vectorstore import VectorStore

log = obtener_logger(__name__)
_TOKEN = re.compile(r"\w{3,}", re.UNICODE)


def _tokens(texto: str) -> set[str]:
    return {t.lower() for t in _TOKEN.findall(texto)}


class Reranker:
    """Combina score semántico, una señal de relevancia de texto y atributos de metadatos."""

    def __init__(self, cfg: Config):
        self.cross = None
        if cfg.get_path("rag.reranker") == "cross_encoder":
            try:
                from sentence_transformers import CrossEncoder

                self.cross = CrossEncoder(cfg.get_path("rag.modelo_reranker"))
            except Exception as e:  # noqa: BLE001 - sin la librería o sin acceso al modelo
                log.warning("No se pudo cargar el cross-encoder (%s): uso el re-ranker léxico.", e)
                self.cross = None

    def puntuar(self, consulta: str, candidatos: list[dict]) -> list[dict]:
        if not candidatos:
            return []
        if self.cross is not None:
            textuales = list(self.cross.predict([(consulta, c["texto"]) for c in candidatos]))
        else:
            q = _tokens(consulta)
            textuales = [len(q & _tokens(c["texto"])) / (len(q) or 1) for c in candidatos]
        for c, t in zip(candidatos, textuales):
            md = c["metadata"]
            bonus = 0.05 * (1 if md.get("vigente") else -1) + 0.01 * float(md.get("version", 1))
            c["score"] = round(0.6 * float(c["score"]) + 0.4 * float(t) + bonus, 4)
        return sorted(candidatos, key=lambda c: c["score"], reverse=True)


class Retriever:
    def __init__(self, cfg: Config | None = None):
        self.cfg = cfg or cargar_config()
        self.store = VectorStore(self.cfg)
        self.embedder = crear_embedder(self.cfg)
        self.reranker = Reranker(self.cfg)
        self.ultima_latencia_s = 0.0

    def _buscar(self, consulta: str, k: int, filtro: dict) -> list[dict]:
        n = min(k * self.cfg.get_path("rag.candidatos_por_k"), max(1, self.store.cantidad()))
        emb = self.embedder.embeber([consulta])[0]
        return self.reranker.puntuar(consulta, self.store.buscar(emb, n, filtro))[:k]

    def buscar_reglas(self, consulta: str, k: int | None = None) -> list[dict]:
        t0 = time.perf_counter()
        k = k or self.cfg.get_path("rag.k_reglas")
        filtro = {"$and": [{"tipo": "regla"}, {"vigente": True}]}
        resultados = self._buscar(consulta, k, filtro)
        if self.cfg.get_path("rag.recuperar_relacionadas"):
            resultados += self.relacionadas(resultados)
        self.ultima_latencia_s = time.perf_counter() - t0
        return resultados

    def relacionadas(self, chunks: list[dict]) -> list[dict]:
        """Para cada regla vigente que reemplaza otra versión, trae la regla equivalente anterior."""
        extra, vistos = [], {c["id"] for c in chunks}
        for c in chunks:
            md = c["metadata"]
            if not md.get("reemplaza") or not md.get("regla_id"):
                continue
            filtro = {"$and": [{"regla_id": md["regla_id"]}, {"vigente": False}]}
            for r in self.store.obtener(filtro):
                if r["id"] not in vistos:
                    r["relacionada_con"] = c["id"]
                    extra.append(r)
                    vistos.add(r["id"])
        return extra

    def buscar_evidencia(self, consulta: str, persona_ids: list[str], k: int | None = None) -> list[dict]:
        """Perfiles y proyectos anteriores de las personas involucradas (filtrado por metadatos)."""
        k = k or self.cfg.get_path("rag.k_evidencia")
        if not persona_ids:
            return []
        perfiles = self.store.obtener({"$and": [{"tipo": "perfil"}, {"persona_id": {"$in": persona_ids}}]})
        historial = [c for c in self._buscar(consulta, k * 3, {"tipo": "proyecto_anterior"})
                     if any(f"|{p}|" in c["metadata"].get("participantes", "") for p in persona_ids)]
        return perfiles + historial[:k]
