"""Cliente LLM con selección dinámica de modelo, caché y registro de tokens/latencia/costo.

Proveedores: anthropic, openai o mock. En modo mock los agentes usan su lógica determinista,
lo que permite correr pruebas y la demo sin claves ni costo.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from typing import Literal

from asignacion.config import Config, cargar_config
from asignacion.logging_utils import obtener_logger

log = obtener_logger(__name__)
Tamano = Literal["chico", "grande"]
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def extraer_json(texto: str) -> dict:
    """Parsea la respuesta como JSON tolerando cercos de código o texto antes y después del objeto."""
    limpio = _FENCE.sub("", texto).strip()
    try:
        return json.loads(limpio)
    except json.JSONDecodeError:
        inicio, fin = limpio.find("{"), limpio.rfind("}")
        if inicio == -1 or fin <= inicio:
            raise
        return json.loads(limpio[inicio : fin + 1])


class ErrorLLM(RuntimeError):
    pass


class ClienteLLM:
    def __init__(self, cfg: Config | None = None):
        self.cfg = cfg or cargar_config()
        self.proveedor = self.cfg.get_path("llm.proveedor", "mock")
        variable = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}.get(self.proveedor)
        if variable and not os.environ.get(variable):
            # Degradación controlada: sin credenciales el sistema sigue funcionando con la lógica
            # determinista de los agentes, y lo deja registrado.
            log.warning("Falta %s: se usa el modo determinista sin LLM.", variable)
            self.proveedor = "mock"
        self.es_mock = self.proveedor == "mock"
        self._cache: dict[str, str] = {}
        self._cliente = None
        if self.proveedor == "anthropic":
            import anthropic

            self._cliente = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
        elif self.proveedor == "openai":
            import openai

            self._cliente = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

    def modelo(self, tamano: Tamano) -> str:
        if self.es_mock:
            return f"mock-{tamano}"
        return self.cfg.get_path(f"llm.modelos.{self.proveedor}.{tamano}")

    def costo(self, tamano: Tamano, entrada: int, salida: int) -> float:
        p = self.cfg.get_path(f"llm.precios_usd_por_millon.{tamano}")
        return round((entrada * p["entrada"] + salida * p["salida"]) / 1e6, 6)

    def _llamar(self, sistema: str, usuario: str, modelo: str, tamano: Tamano) -> tuple[str, int, int]:
        max_tokens = self.cfg.get_path(f"llm.max_tokens.{tamano}")
        if self.proveedor == "anthropic":
            r = self._cliente.messages.create(
                model=modelo, max_tokens=max_tokens, system=sistema, messages=[{"role": "user", "content": usuario}])
            texto = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
            if getattr(r, "stop_reason", "") == "max_tokens":
                log.warning("La respuesta de %s se cortó por max_tokens (%d).", modelo, max_tokens)
            return texto, r.usage.input_tokens, r.usage.output_tokens
        if self.proveedor == "openai":
            r = self._cliente.chat.completions.create(
                model=modelo, max_completion_tokens=max_tokens,
                messages=[{"role": "system", "content": sistema}, {"role": "user", "content": usuario}])
            return r.choices[0].message.content or "", r.usage.prompt_tokens, r.usage.completion_tokens
        raise ErrorLLM("El proveedor mock no realiza llamadas: usar la lógica determinista del agente.")

    def completar(self, sistema: str, usuario: str, tamano: Tamano = "chico",
                  json_salida: bool = True) -> tuple[dict | str, dict]:
        """Devuelve (respuesta, uso). `uso` registra modelo, tokens, latencia, costo y si hubo caché."""
        modelo = self.modelo(tamano)
        clave = hashlib.sha256(f"{modelo}\n{sistema}\n{usuario}".encode()).hexdigest()
        t0 = time.perf_counter()
        en_cache = self.cfg.get_path("llm.cache") and clave in self._cache
        if en_cache:
            texto, entrada, salida = self._cache[clave], 0, 0
        else:
            try:
                texto, entrada, salida = self._llamar(sistema, usuario, modelo, tamano)
            except ErrorLLM:
                raise
            except Exception as e:  # errores de red, cuota, autenticación
                log.error("Fallo en la llamada al LLM (%s): %s", modelo, e)
                raise ErrorLLM(str(e)) from e
            self._cache[clave] = texto
        uso = {"modelo": modelo, "tamano": tamano, "tokens_entrada": entrada, "tokens_salida": salida,
               "latencia_s": round(time.perf_counter() - t0, 3), "cache": bool(en_cache),
               "costo_usd": self.costo(tamano, entrada, salida)}
        if not json_salida:
            return texto, uso
        try:
            return extraer_json(texto), uso
        except json.JSONDecodeError as e:
            raise ErrorLLM(f"Respuesta no es JSON válido: {texto[:200]}") from e


def uso_estimado(tamano: Tamano, sistema: str, usuario: str, salida: str) -> dict:
    """En modo mock se estiman los tokens (≈4 caracteres por token) para poder medir el contexto."""
    entrada, sal = (len(sistema) + len(usuario)) // 4, len(salida) // 4
    return {"modelo": f"mock-{tamano}", "tamano": tamano, "tokens_entrada": entrada,
            "tokens_salida": sal, "latencia_s": 0.0, "cache": False, "costo_usd": 0.0}
