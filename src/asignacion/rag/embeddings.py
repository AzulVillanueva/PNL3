"""Embeddings intercambiables: TF-IDF (sin descargas, para pruebas) o sentence-transformers."""

from __future__ import annotations

import logging
import pickle
from pathlib import Path
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    def embeber(self, textos: list[str]) -> np.ndarray: ...


class TfidfEmbedder:
    def __init__(self, ruta_modelo: Path):
        self.ruta = ruta_modelo
        self.vectorizador = None
        if ruta_modelo.exists():
            self.vectorizador = pickle.loads(ruta_modelo.read_bytes())

    def ajustar(self, textos: list[str]) -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.vectorizador = TfidfVectorizer(strip_accents="unicode", lowercase=True, analyzer="char_wb",
                                            ngram_range=(3, 5), sublinear_tf=True)
        self.vectorizador.fit(textos)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_bytes(pickle.dumps(self.vectorizador))

    def embeber(self, textos: list[str]) -> np.ndarray:
        if self.vectorizador is None:
            raise RuntimeError("TF-IDF sin ajustar: ejecutá `make ingesta`.")
        m = self.vectorizador.transform(textos).toarray().astype("float32")
        normas = np.linalg.norm(m, axis=1, keepdims=True)
        return m / np.where(normas == 0, 1, normas)


class SentenceTransformerEmbedder:
    def __init__(self, modelo: str):
        from sentence_transformers import SentenceTransformer

        self.modelo = SentenceTransformer(modelo)

    def ajustar(self, textos: list[str]) -> None:  # no requiere ajuste
        return None

    def embeber(self, textos: list[str]) -> np.ndarray:
        return np.asarray(self.modelo.encode(textos, normalize_embeddings=True), dtype="float32")


def crear_embedder(cfg) -> TfidfEmbedder | SentenceTransformerEmbedder:
    if cfg.get_path("rag.embeddings") == "sentence_transformers":
        try:
            return SentenceTransformerEmbedder(cfg.get_path("rag.modelo_embeddings"))
        except Exception as e:  # noqa: BLE001 - sin la librería o sin acceso al modelo
            logging.getLogger(__name__).warning("No se pudo cargar %s (%s): uso TF-IDF.",
                                                cfg.get_path("rag.modelo_embeddings"), e)
    return TfidfEmbedder(cfg.ruta("datos_procesados") / "tfidf.pkl")
