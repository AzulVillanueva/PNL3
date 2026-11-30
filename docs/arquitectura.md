# Arquitectura

## Flujo de datos

```mermaid
flowchart TD
    A[Consulta del gerente<br/>POST /simular] --> B{Guardrails de entrada}
    B -- bloqueada --> Z[Respuesta de rechazo + auditoría]
    B -- ok --> C[Agente planificador<br/>LLM chico: consulta → cambios de disponibilidad]
    C -- sin cambios --> R
    C --> D[Herramienta: motor CP-SAT<br/>reasignación con mínimo cambio]
    D --> E[Agente verificador<br/>RAG: reglas vigentes + evidencia de personas]
    E -- correcciones y quedan iteraciones --> F[Aplicar exclusiones]
    F --> D
    E -- aprobado o tope alcanzado --> R[Redacción con citas<br/>LLM chico] --> S{Guardrails de salida} --> T[Respuesta + métricas]
```

## Componentes

| Componente | Módulo | Responsabilidad |
|---|---|---|
| API | `api/main.py` | Autenticación, rate limit, validación, auditoría, métricas por solicitud |
| Orquestador | `agents/grafo.py` | Grafo LangGraph con estado tipado y ciclo de corrección acotado |
| Planificador | `agents/planificador.py` | Interpreta la consulta (LLM chico o intérprete determinista) e invoca la herramienta |
| Motor | `motor/solver.py` | OR-Tools CP-SAT: disponibilidad, máximo de proyectos, mínimo de horas, nivel, exclusiones; minimiza déficit y cambios |
| Verificador | `agents/verificador.py` | Formula su búsqueda a partir del plan, recupera reglas y evidencia, devuelve aprobación o correcciones |
| RAG | `rag/` | Chroma persistente, embeddings intercambiables, re-ranking y recuperación relacionada |
| Ingesta | `rag/ingesta.py`, `features/chunking.py` | Front matter → metadatos; chunk por sección; cuarentena de documentos sospechosos |
| LLM | `llm/cliente.py` | Selección de modelo por tarea, caché, tokens, latencia y costo; proveedores anthropic/openai/mock |
| Seguridad | `seguridad/` | Guardrails, rate limit, auditoría |
| Evaluación | `evaluacion/` | Métricas de RAG, agentes y modelo; reporte en `reports/` |

## Por qué el LLM no decide la factibilidad

El motor CP-SAT es la fuente de verdad sobre si un plan entra. Los agentes interpretan, verifican contra
reglas escritas en lenguaje natural y explican. Las reglas que el motor no conoce (por ejemplo, R-04,
antigüedad en proyectos críticos) viven solo en los documentos: el verificador las recupera por RAG y,
si se violan, pide una corrección que el motor vuelve a resolver.

## Metadatos en el RAG

Cada chunk se almacena así:

```json
{"id": "a5166f6bd8b0",
 "text": "R-04 Antigüedad en proyectos críticos. Las personas con menos de seis meses...",
 "embedding": [0.01, "..."],
 "metadata": {"documento": "Política de asignación de equipos", "seccion": "R-04 Antigüedad en proyectos críticos",
              "regla_id": "R-04", "version": 2, "vigente": true, "fecha": "2026-02-15",
              "reemplaza": "Política de asignación de equipos v1", "fuente": "Gerencia de Proyectos",
              "tipo": "regla", "archivo": "reglas/politica_asignacion_v2.md"}}
```

| Uso | Implementación |
|---|---|
| Filtrado | `tipo = regla AND vigente = true`; evidencia por `persona_id` / `participantes` |
| Contexto del LLM | documento, sección y versión acompañan cada chunk y forman la cita `[R-04 v2]` |
| Recuperación relacionada | si la regla vigente tiene `reemplaza`, se trae la misma `regla_id` de la versión anterior |
| Re-ranking | 0,6 · similitud semántica + 0,4 · señal textual (léxica o cross-encoder) + bonus por vigencia y versión |
| Embeddings enriquecidos | `[documento | sección] texto` antes de embeber (configurable) |
