# Análisis de superficie de ataque (OWASP)

Referencias: *OWASP Top 10 for LLM Applications 2025* (LLM01–LLM10) y *OWASP Agentic AI – Threats and
Mitigations* (amenazas de agentes: abuso de herramientas, envenenamiento de memoria, comunicación entre
agentes, agencia excesiva). Se analiza toda la superficie; la columna **Estado** indica qué se implementó
en esta prueba de concepto (✅), qué está parcialmente cubierto (◐) y qué queda como mejora (⬜).

## 1. Mapa de la superficie de ataque

```mermaid
flowchart LR
    U([Gerente / cliente HTTP]) -->|1. Entrada| API[FastAPI]
    API --> G[Guardrails de entrada]
    G --> PL[Agente planificador]
    PL -->|4. Uso de herramientas| M[Motor CP-SAT]
    PL <-->|3. Comunicación entre agentes| VE[Agente verificador]
    VE -->|2. Recuperación| VS[(Chroma: reglas, perfiles, historial)]
    ING[Ingesta de documentos] -->|2b. Envenenamiento| VS
    PL & VE -->|5. Llamadas al LLM| LLM[(Proveedor LLM)]
    VE --> R[Redacción y guardrails de salida]
    R -->|6. Salida| U
    API -.->|7. Logs y auditoría| L[(logs/)]
```

| # | Punto de entrada | Activo expuesto | Actor de amenaza |
|---|---|---|---|
| 1 | `POST /simular` (texto libre) | Prompts del sistema, decisiones de asignación | Usuario malicioso o cuenta comprometida |
| 2 | Recuperación desde Chroma | Contexto que lee el verificador | Autor de un documento del corpus |
| 2b | Ingesta (`make ingesta`, `/admin/reindexar`) | Integridad del corpus | Insider o fuente externa no confiable |
| 3 | Mensajes planificador ↔ verificador | Lógica de corrección del plan | Salida manipulada de un agente |
| 4 | Herramienta `simular_asignacion` | Plan de asignación | LLM inducido a llamadas indebidas |
| 5 | API del proveedor LLM | Datos de personas, costo | Proveedor, red, abuso de cuota |
| 6 | Respuesta al usuario | Datos personales, enlaces | Exfiltración vía markdown/URL |
| 7 | Logs y auditoría | Consultas, claves | Acceso no autorizado a logs |

## 2. Riesgos, mitigaciones y estado

| Riesgo OWASP | Dónde aplica | Mitigación | Estado | Código |
|---|---|---|---|---|
| **LLM01** Prompt injection directa | Entrada | Normalización NFKC, eliminación de caracteres invisibles, detección de patrones (es/en), límite de largo; la consulta se bloquea antes de llegar al LLM | ✅ | `seguridad/guardrails.py::validar_entrada` |
| **LLM01** Prompt injection indirecta | Recuperación | Contenido recuperado delimitado en `<documento>` y declarado como datos en el prompt; se neutralizan `<` `>`; cuarentena en ingesta | ✅ | `envolver_documentos`, `prompts.REGLA_DATOS` |
| **LLM02** Divulgación de información sensible | Salida, logs | Datos sintéticos; la salida elimina URLs e imágenes markdown; la auditoría guarda hash y largo de la consulta, no el texto; claves fuera del repo (`.env`) | ✅ | `validar_salida`, `seguridad/auditoria.py` |
| **LLM03** Cadena de suministro | Dependencias, modelos | Versiones mínimas declaradas; modelos de HF configurables. Falta: hashes de dependencias y escaneo (pip-audit) | ◐ | `requirements.txt` |
| **LLM04** Envenenamiento de datos | Ingesta | Lista blanca de carpetas fuente, tamaño máximo, detección de instrucciones embebidas → cuarentena; reindexación solo con clave de administración | ✅ | `validar_documento`, `rag/ingesta.py` |
| **LLM05** Manejo inseguro de salidas | Agentes y API | Toda salida del LLM se valida con Pydantic; si falla, se usa la lógica determinista; las salidas no se ejecutan como código | ✅ | `schemas.py`, agentes |
| **LLM06** Agencia excesiva | Herramientas | Una sola herramienta en lista blanca; argumentos validados; el verificador solo puede pedir `excluir` sobre personas/pares del plan; tope de iteraciones; el LLM nunca decide factibilidad (lo decide CP-SAT) | ✅ | `invocar_herramienta`, `validar_correcciones` |
| **LLM07** Filtración del prompt de sistema | Entrada | Patrones de extracción bloqueados; el prompt no contiene secretos | ✅ | `PATRONES_INYECCION` |
| **LLM08** Debilidades de vectores y embeddings | Chroma | Filtros por metadatos (vigencia, tipo, persona); colección única local. Falta: control de acceso por documento y por usuario | ◐ | `rag/retriever.py` |
| **LLM09** Desinformación / alucinación | Respuesta | Hechos calculados por el motor; citas validadas contra los chunks recuperados; métrica de fidelidad de la explicación | ✅ | `validar_salida`, evaluación |
| **LLM10** Consumo sin límites | API, LLM | Rate limit por clave, largo máximo, `max_tokens`, límite de contexto, tope de iteraciones, caché, modelo chico para tareas simples | ✅ | `rate_limit.py`, `config.yaml` |
| **Agéntico** Comunicación entre agentes | Planificador ↔ verificador | Mensajes con esquema cerrado (`de`, `para`, `tipo`); mensajes inválidos se rechazan | ✅ | `validar_mensaje` |
| **Agéntico** Abuso de herramientas | Motor | Lista blanca y validación de argumentos; la herramienta solo lee datos y simula, no escribe | ✅ | `planificador.HERRAMIENTAS` |
| **Agéntico** Repudio / falta de trazabilidad | Todo el flujo | Auditoría JSONL por solicitud (id, cliente hasheado, motivos de bloqueo, tokens, costo) y logging por niveles | ✅ | `auditoria.py`, `logging_utils.py` |
| **Agéntico** Suplantación de identidad | API | Clave por cliente comparada en tiempo constante; endpoint de administración separado. Falta: OAuth/roles y rotación de claves | ◐ | `api/main.py` |
| Supervisión humana | Decisión final | El sistema simula y propone; no modifica el plan vigente. La aprobación queda en el gerente | ✅ | diseño |

## 3. Riesgos residuales y mejoras

- La detección por patrones es evitable con paráfrasis: se puede sumar un clasificador de inyección
  (por ejemplo, un modelo de Hugging Face entrenado para eso) como segunda capa.
- Falta control de acceso a nivel de documento (que cada gerente vea solo a su equipo).
- Faltan pruebas de *red teaming* sistemáticas (por ejemplo, con `garak` o `promptfoo`).
- El rate limit está en memoria: en producción debería ir en un almacén compartido (Redis).
