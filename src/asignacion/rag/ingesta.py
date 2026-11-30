"""Pipeline de ingesta: lectura -> control de seguridad -> chunking con metadatos -> embeddings -> índice."""

from __future__ import annotations

import json

from asignacion.config import cargar_config
from asignacion.features.chunking import chunkear, leer_corpus, texto_para_embedding
from asignacion.logging_utils import obtener_logger
from asignacion.rag.embeddings import crear_embedder
from asignacion.rag.vectorstore import VectorStore
from asignacion.seguridad.guardrails import validar_documento

log = obtener_logger(__name__)
TIPO_POR_CARPETA = {"reglas": "regla", "perfiles": "perfil", "historial": "proyecto_anterior"}


def ingestar() -> dict:
    cfg = cargar_config()
    raiz = cfg.ruta("datos_raw")
    chunks, cuarentena = [], []
    for ruta, texto in leer_corpus(raiz):
        control = validar_documento(ruta, raiz, texto)
        if not control.permitido:
            cuarentena.append({"archivo": str(ruta.relative_to(raiz)), "motivos": control.motivos})
            log.warning("Documento en cuarentena %s: %s", ruta.name, control.motivos)
            continue
        carpeta = ruta.relative_to(raiz).parts[0]
        chunks.extend(chunkear(texto, str(ruta.relative_to(raiz)), TIPO_POR_CARPETA.get(carpeta, "regla")))

    enriquecido = cfg.get_path("rag.embeddings_enriquecidos")
    textos = [texto_para_embedding(c, enriquecido) for c in chunks]
    embedder = crear_embedder(cfg)
    embedder.ajustar(textos)
    store = VectorStore(cfg)
    store.reiniciar()
    store.agregar(chunks, embedder.embeber(textos))

    procesados = cfg.ruta("datos_procesados")
    procesados.mkdir(parents=True, exist_ok=True)
    with open(procesados / "chunks.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks)
    resumen = {"chunks": len(chunks), "cuarentena": cuarentena}
    log.info("Ingesta completa: %d chunks indexados, %d documentos en cuarentena", len(chunks), len(cuarentena))
    return resumen


if __name__ == "__main__":
    ingestar()
