"""Registro de auditoría en JSONL: no guarda la consulta en claro, solo su hash y largo."""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone

from asignacion.config import cargar_config

_LOCK = threading.Lock()


def _hash(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def registrar(evento: str, consulta: str = "", clave: str = "", **datos) -> None:
    ruta = cargar_config().ruta("logs") / "auditoria.jsonl"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    registro = {
        "ts": datetime.now(timezone.utc).isoformat(), "evento": evento,
        "consulta_hash": _hash(consulta) if consulta else None, "consulta_largo": len(consulta),
        "cliente": _hash(clave) if clave else None, **datos,
    }
    with _LOCK, open(ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False, default=str) + "\n")
