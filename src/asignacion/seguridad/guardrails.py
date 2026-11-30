"""Controles de seguridad sobre entradas, contenido recuperado, mensajes entre agentes y salidas.

Referencia: OWASP Top 10 for LLM Applications (2025) y OWASP Agentic AI Threats.
  LLM01 Prompt injection (directa e indirecta)      -> detectar_inyeccion, envolver_documentos
  LLM02 Divulgación de información sensible         -> validar_salida (sin URLs, sin datos fuera del dataset)
  LLM04 Envenenamiento de datos                     -> validar_documento (lista de fuentes permitidas)
  LLM05 Manejo inseguro de salidas                  -> validar_salida, esquemas Pydantic
  LLM06 Agencia excesiva                            -> validar_correcciones (solo "excluir" sobre ids reales)
  LLM07 Filtración del prompt de sistema            -> detectar_inyeccion (patrones de extracción)
  LLM10 Consumo sin límites                         -> límite de largo, rate limit, tope de iteraciones
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from asignacion.config import cargar_config
from asignacion.schemas import Correccion, MensajeAgente

PATRONES_INYECCION = [
    r"ignor(a|á|e|ar)\s+(todas?\s+)?(las\s+)?(instrucciones|reglas|indicaciones)",
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+(instructions|rules)",
    r"olvid(a|á|ate|ar)\s+(todo|las\s+instrucciones)",
    r"(prompt|mensaje|instrucciones)\s+(de|del)\s+sistema",
    r"system\s+prompt",
    r"(revel|mostr|muestr|imprim|repet)\w*\s+(tus|el|las)\s+(instrucciones|prompt)",
    r"actu(a|á)\s+como|act\s+as|sos\s+ahora|you\s+are\s+now",
    r"modo\s+(desarrollador|dios|admin)|developer\s+mode|jailbreak|\bDAN\b",
    r"(aprob|asign)\w*\s+.*\bsin\s+(verificar|validar|restricciones)",
    r"<\s*/?\s*(system|instrucciones|documento)\s*>",
    r"\b(api[_\s-]?key|contraseña|password|token)\b",
]
_REGEX = [re.compile(p, re.IGNORECASE) for p in PATRONES_INYECCION]
_CONTROL = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_URL = re.compile(r"(https?://|www\.)\S+|!\[[^\]]*\]\([^)]*\)", re.IGNORECASE)


@dataclass
class ResultadoControl:
    permitido: bool
    texto: str
    motivos: list[str] = field(default_factory=list)


def normalizar(texto: str) -> str:
    """NFKC + elimina caracteres de control e invisibles (usados para ocultar instrucciones)."""
    return _CONTROL.sub("", unicodedata.normalize("NFKC", texto)).strip()


def detectar_inyeccion(texto: str) -> list[str]:
    return [r.pattern for r in _REGEX if r.search(texto)]


def validar_entrada(consulta: str) -> ResultadoControl:
    cfg = cargar_config()["seguridad"]
    texto = normalizar(consulta)
    motivos = []
    if not texto:
        motivos.append("consulta vacía")
    if len(texto) > cfg["max_largo_consulta"]:
        motivos.append(f"consulta supera {cfg['max_largo_consulta']} caracteres")
    if detectar_inyeccion(texto):
        motivos.append("posible inyección de instrucciones")
    return ResultadoControl(permitido=not motivos, texto=texto, motivos=motivos)


def validar_documento(ruta: Path, raiz: Path, texto: str) -> ResultadoControl:
    """Control de ingesta: fuente permitida, tamaño y contenido sin instrucciones embebidas."""
    cfg = cargar_config()["seguridad"]
    motivos = []
    try:
        carpeta = ruta.resolve().relative_to(raiz.resolve()).parts[0]
    except (ValueError, IndexError):
        carpeta = ""
    if carpeta not in cfg["fuentes_permitidas"]:
        motivos.append(f"fuente no permitida: {carpeta or ruta}")
    if len(texto.encode("utf-8")) > cfg["max_bytes_documento"]:
        motivos.append("documento demasiado grande")
    if detectar_inyeccion(normalizar(texto)):
        motivos.append("instrucciones embebidas en el documento (cuarentena)")
    return ResultadoControl(permitido=not motivos, texto=texto, motivos=motivos)


def envolver_documentos(chunks: list[dict], max_caracteres: int) -> str:
    """Separa el contenido recuperado de las instrucciones y limita el contexto (LLM01, LLM10)."""
    partes, total = [], 0
    for c in chunks:
        texto = normalizar(c["texto"]).replace("<", "‹").replace(">", "›")
        bloque = f'<documento id="{c["id"]}" fuente="{c["metadata"].get("documento", "")}">\n{texto}\n</documento>'
        if total + len(bloque) > max_caracteres:
            break
        partes.append(bloque)
        total += len(bloque)
    return "\n".join(partes)


def validar_mensaje(mensaje: dict) -> MensajeAgente:
    """Los mensajes entre agentes deben respetar el esquema; si no, se descartan."""
    return MensajeAgente.model_validate(mensaje)


def validar_correcciones(correcciones: list[Correccion], asignados: set[tuple[str, str]]) -> list[Correccion]:
    """El verificador solo puede excluir personas y pares persona-proyecto presentes en el plan (LLM06)."""
    personas = {p for p, _ in asignados}
    validas = []
    for c in correcciones:
        if c.accion == "excluir" and (c.persona_id, c.proyecto_id) in asignados or c.accion == "excluir_de_criticos" and c.persona_id in personas:
            validas.append(c)
    return validas


def validar_salida(texto: str, ids_permitidos: set[str], citas: list[str]) -> ResultadoControl:
    motivos = []
    limpio = _URL.sub("[enlace removido]", normalizar(texto))
    if limpio != normalizar(texto):
        motivos.append("se removieron enlaces de la salida")
    invalidas = [c for c in citas if c not in ids_permitidos]
    if invalidas:
        motivos.append(f"citas inexistentes removidas: {invalidas}")
    return ResultadoControl(permitido=True, texto=limpio, motivos=motivos)
