"""Parsing de documentos Markdown con front matter y chunking por sección con metadatos.

Los metadatos se extraen durante el parsing (documento, sección, versión, vigencia, fuente, ...)
y se asocian a cada chunk durante la ingesta:

    {"id": "...", "text": "...", "embedding": [...],
     "metadata": {"documento": "...", "seccion": "...", "version": 2, "vigente": true, ...}}
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

_FRONT = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)
_SECCION = re.compile(r"^##\s+(.+)$", re.MULTILINE)
_REGLA_ID = re.compile(r"^([A-Z]-\d{2})\b")


def parsear(texto: str) -> tuple[dict, str]:
    m = _FRONT.match(texto)
    if not m:
        return {}, texto
    return yaml.safe_load(m.group(1)) or {}, m.group(2)


def _metadata_escalar(meta: dict) -> dict:
    """Chroma solo admite metadatos escalares: las listas se serializan como '|E01|E05|'."""
    salida = {}
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, list):
            salida[k] = "|" + "|".join(map(str, v)) + "|"
        elif isinstance(v, (str, int, float, bool)):
            salida[k] = v
        else:
            salida[k] = str(v)
    return salida


def chunkear(texto: str, fuente: str, tipo_por_defecto: str = "regla") -> list[dict]:
    meta, cuerpo = parsear(texto)
    meta.setdefault("tipo", tipo_por_defecto)
    meta["archivo"] = fuente
    titulo = next((ln[2:].strip() for ln in cuerpo.splitlines() if ln.startswith("# ")), "")
    partes = _SECCION.split(cuerpo)
    chunks = []
    # partes = [preambulo, titulo_sec1, cuerpo_sec1, titulo_sec2, cuerpo_sec2, ...]
    for i in range(1, len(partes), 2):
        seccion, contenido = partes[i].strip(), partes[i + 1].strip()
        if not contenido:
            continue
        m = _REGLA_ID.match(seccion)
        md = _metadata_escalar({**meta, "titulo": titulo, "seccion": seccion,
                                "regla_id": m.group(1) if m else None})
        version = md.get("version", 1)
        base = f"{md.get('regla_id') or seccion}-v{version}-{fuente}"
        cid = hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]
        prefijo = "" if meta["tipo"] == "regla" else f"{titulo}. "
        chunks.append({"id": cid, "texto": f"{prefijo}{seccion}. {contenido}", "metadata": md})
    return chunks


def texto_para_embedding(chunk: dict, enriquecido: bool) -> str:
    """Embeddings enriquecidos: antepone documento y sección al texto (opción 5 de la cátedra)."""
    if not enriquecido:
        return chunk["texto"]
    md = chunk["metadata"]
    return f"[{md.get('documento', '')} | {md.get('seccion', '')}] {chunk['texto']}"


def leer_corpus(raiz: Path) -> list[tuple[Path, str]]:
    return [(p, p.read_text(encoding="utf-8")) for p in sorted(raiz.rglob("*.md"))]
