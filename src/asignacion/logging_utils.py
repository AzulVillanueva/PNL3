"""Logging con niveles, a consola y a archivo."""

from __future__ import annotations

import logging
import warnings

from asignacion.config import cargar_config

_CONFIGURADO = False


def obtener_logger(nombre: str) -> logging.Logger:
    global _CONFIGURADO
    if not _CONFIGURADO:
        cfg = cargar_config()
        carpeta = cfg.ruta("logs")
        carpeta.mkdir(parents=True, exist_ok=True)
        formato = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
        logging.basicConfig(
            level=getattr(logging, cfg.get_path("logging.nivel", "INFO")),
            format=formato,
            handlers=[logging.StreamHandler(), logging.FileHandler(carpeta / "app.log", encoding="utf-8")],
        )
        # Ruido conocido de librerías de terceros.
        warnings.filterwarnings("ignore", category=FutureWarning)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("chromadb").setLevel(logging.WARNING)
        _CONFIGURADO = True
    return logging.getLogger(nombre)
