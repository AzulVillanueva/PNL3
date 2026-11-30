"""Base vectorial persistente (Chroma) con embeddings provistos por el sistema."""

from __future__ import annotations

import chromadb

from asignacion.config import Config


class VectorStore:
    def __init__(self, cfg: Config):
        self.cliente = chromadb.PersistentClient(path=str(cfg.ruta("vectorstore")))
        self.nombre = cfg.get_path("rag.coleccion")
        self.coleccion = self.cliente.get_or_create_collection(self.nombre, metadata={"hnsw:space": "cosine"})

    def reiniciar(self) -> None:
        self.cliente.delete_collection(self.nombre)
        self.coleccion = self.cliente.get_or_create_collection(self.nombre, metadata={"hnsw:space": "cosine"})

    def agregar(self, chunks: list[dict], embeddings) -> None:
        self.coleccion.add(ids=[c["id"] for c in chunks], documents=[c["texto"] for c in chunks],
                           metadatas=[c["metadata"] for c in chunks], embeddings=embeddings.tolist())

    def buscar(self, embedding, n: int, filtro: dict | None = None) -> list[dict]:
        r = self.coleccion.query(query_embeddings=[embedding.tolist()], n_results=n, where=filtro)
        return [{"id": i, "texto": d, "metadata": m, "score": 1 - dist}
                for i, d, m, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])]

    def obtener(self, filtro: dict) -> list[dict]:
        r = self.coleccion.get(where=filtro)
        return [{"id": i, "texto": d, "metadata": m, "score": 0.0}
                for i, d, m in zip(r["ids"], r["documents"], r["metadatas"])]

    def cantidad(self) -> int:
        return self.coleccion.count()
