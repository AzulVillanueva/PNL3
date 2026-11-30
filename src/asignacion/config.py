"""Carga de configuración externa (config/config.yaml + variables de entorno)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]


class Config(dict):
    """Diccionario con acceso por puntos: cfg.get_path('rag.k_reglas')."""

    def get_path(self, ruta: str, default: Any = None) -> Any:
        nodo: Any = self
        for parte in ruta.split("."):
            if not isinstance(nodo, dict) or parte not in nodo:
                return default
            nodo = nodo[parte]
        return nodo

    def ruta(self, clave: str) -> Path:
        """Devuelve una ruta absoluta a partir de una clave de la sección `rutas`."""
        p = Path(self["rutas"][clave])
        return p if p.is_absolute() else RAIZ / p


@lru_cache(maxsize=1)
def cargar_config(ruta: str | None = None) -> Config:
    load_dotenv(RAIZ / ".env")
    archivo = Path(ruta or os.getenv("ASIGNACION_CONFIG", RAIZ / "config" / "config.yaml"))
    with open(archivo, encoding="utf-8") as f:
        cfg = Config(yaml.safe_load(f))
    # Las variables de entorno pisan la configuración del archivo.
    if os.getenv("LLM_PROVIDER"):
        cfg["llm"]["proveedor"] = os.environ["LLM_PROVIDER"]
    return cfg
