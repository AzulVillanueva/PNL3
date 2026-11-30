"""Configuración de pruebas: proveedor mock, embeddings TF-IDF y rutas temporales para índices y logs."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
_TMP = Path(tempfile.mkdtemp(prefix="asignacion_tests_"))


def pytest_configure(config):
    cfg = yaml.safe_load((RAIZ / "config" / "config.yaml").read_text(encoding="utf-8"))
    cfg["llm"]["proveedor"] = "mock"
    cfg["rag"].update({"embeddings": "tfidf", "reranker": "lexico"})
    cfg["rutas"].update({
        "datos_raw": str(RAIZ / "data" / "raw"), "datos_procesados": str(_TMP / "processed"),
        "vectorstore": str(_TMP / "processed" / "vectorstore"), "cache_llm": str(_TMP / "cache"),
        "eval": str(RAIZ / "data" / "eval" / "consultas.json"), "reportes": str(_TMP / "reports"),
        "logs": str(_TMP / "logs"),
    })
    ruta = _TMP / "config.yaml"
    ruta.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    os.environ.update({"ASIGNACION_CONFIG": str(ruta), "LLM_PROVIDER": "mock",
                       "API_KEYS": "clave-test", "ADMIN_API_KEY": "admin-test"})


@pytest.fixture(scope="session")
def indice():
    """Genera los datos si faltan e indexa el corpus una vez por sesión."""
    if not (RAIZ / "data" / "raw" / "personas.json").exists():
        from asignacion.data.generar_sinteticos import generar

        generar()
    from asignacion.rag.ingesta import ingestar

    return ingestar()


@pytest.fixture(scope="session")
def grafo(indice):
    from asignacion.agents.grafo import construir_grafo

    return construir_grafo()
