# Asistente multiagente de asignación de equipos

Prueba de concepto para **Procesamiento del Lenguaje Natural III** (Maestría en Inteligencia Artificial, FIUBA).
Autora: **Cecilia Azul Villanueva** · Trabajo individual.

Un gerente pregunta en lenguaje natural *«Si Ana pasa de 30 a 15 horas esta semana, ¿podemos cubrir los
proyectos?»*. Un **agente planificador** traduce la consulta en cambios de disponibilidad y simula la
reasignación con un motor de optimización (**OR-Tools CP-SAT**). Un **agente verificador** recupera por
**RAG** las reglas vigentes de la organización y la evidencia de las personas involucradas, contrasta el plan
y, si encuentra un incumplimiento, le pide una corrección al planificador. La respuesta explica la
reasignación o el déficit, con citas a las reglas.

> Principio de diseño: **la IA propone y el motor verifica**. El LLM interpreta, contrasta y explica; la
> factibilidad la decide siempre CP-SAT, de forma determinista.

Este módulo es una parte del trabajo final de la maestría (asistente para planificar y replanificar equipos
respetando las reglas de la organización).

---

## Cumplimiento de los requisitos del trabajo

| Requisito                                        | Implementación                                                                                                                                                    | Dónde                                                                     |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------- |
| API funcional                                    | FastAPI con `/simular`, `/salud`, `/admin/reindexar` y documentación OpenAPI en `/docs`                                                                   | `src/asignacion/api/main.py`                                             |
| Al menos dos agentes con comunicación dinámica | Planificador y verificador intercambian mensajes estructurados; el verificador puede pedir correcciones (ciclo acotado de retroalimentación)                      | `agents/planificador.py`, `agents/verificador.py`, `agents/grafo.py` |
| RAG con retriever-ranker y trazabilidad          | Chroma + embeddings + re-ranking (léxico o cross-encoder) + filtros y recuperación relacionada por metadatos; cada respuesta cita documento, sección y versión | `rag/retriever.py`, `features/chunking.py`                             |
| Medidas de seguridad                             | Control de acceso por clave, filtrado de entradas, cuarentena en ingesta, validación de mensajes y salidas, rate limit, auditoría                                | `seguridad/`, `docs/seguridad_owasp.md`                                |
| Flujo completo y modular                         | Entrada → planificador → motor → verificador → redacción → salida, en un grafo LangGraph con nodos desacoplados y cronometrados                              | `agents/grafo.py`                                                        |
| Optimización de costo y latencia                | Modelo chico para interpretar y redactar, grande solo para verificar; caché de respuestas; límite de contexto y de `max_tokens`; temperatura 0                 | `llm/cliente.py`, `config/config.yaml`                                 |
| Evaluación y métricas                          | Tiempo de respuesta, tokens, costo, fidelidad semántica; coherencia de decisiones, iteraciones, redundancia; precision@k, recall@k, MRR, contexto útil           | `evaluacion/`, `reports/evaluacion.md`                                 |
| Acción final automática (opcional)             | Registro de auditoría en JSONL por cada solicitud                                                                                                                 | `seguridad/auditoria.py`                                                 |
| Análisis de superficie de ataque (OWASP)        | Mapa de la superficie y tabla LLM01–LLM10 + amenazas agénticas, con estado de implementación                                                                    | `docs/seguridad_owasp.md`                                                |
| Integración de metadatos (recomendado)          | Filtrado, contexto del LLM, recuperación relacionada, re-ranking y embeddings enriquecidos                                                                        | `docs/arquitectura.md`                                                   |

## Arquitectura

```mermaid
flowchart TD
    A[Consulta del gerente] --> B{Guardrails de entrada}
    B -- bloqueada --> Z[Rechazo + auditoría]
    B -- ok --> C[Agente planificador]
    C --> D[Motor CP-SAT]
    D --> E[Agente verificador + RAG]
    E -- correcciones --> D
    E -- aprobado --> R[Respuesta con citas] --> S{Guardrails de salida}
```

Detalle de componentes y del uso de metadatos: [`docs/arquitectura.md`](docs/arquitectura.md).

## Estructura del repositorio

```
├── config/config.yaml          # parámetros, modelos, rutas y límites (sin credenciales)
├── data/
│   ├── raw/                    # datos sintéticos: personas, proyectos, plan vigente, reglas, perfiles, historial
│   ├── processed/              # chunks e índice vectorial (se generan con `make ingesta`)
│   └── eval/consultas.json     # conjunto de evaluación (consultas, ataques y recuperación)
├── docs/                       # arquitectura, análisis OWASP, informe técnico (PDF) y presentación
├── reports/                    # resultados de la evaluación
├── src/asignacion/
│   ├── agents/                 # planificador, verificador y grafo LangGraph
│   ├── api/                    # FastAPI
│   ├── data/                   # generador de datos sintéticos y cargadores
│   ├── evaluacion/             # métricas y ejecución de la evaluación
│   ├── features/               # parsing y chunking con metadatos
│   ├── llm/                    # cliente LLM (selección de modelo, caché, costo)
│   ├── motor/                  # motor de asignación OR-Tools CP-SAT
│   ├── prompts/                # prompts del sistema
│   ├── rag/                    # embeddings, Chroma, retriever, re-ranker e ingesta
│   └── seguridad/              # guardrails, rate limit y auditoría
├── tests/                      # pruebas unitarias y de integración (pytest)
├── Makefile · pyproject.toml · requirements.txt · .env.example
```

## Instalación

Requiere Python 3.10 o superior.

```bash
python -m venv .venv && source .venv/bin/activate
make install                 # dependencias + paquete en modo editable
cp .env.example .env         # completar claves si se usa un LLM real
make datos ingesta           # datos sintéticos (ya incluidos) e índice vectorial
make test                    # 37 pruebas
```

El sistema usa **Claude** por defecto (Haiku para interpretar y redactar, Sonnet para verificar): basta con
poner `ANTHROPIC_API_KEY` en `.env`. Para OpenAI, `LLM_PROVIDER=openai` y `OPENAI_API_KEY`.

**Degradación controlada.** Si el LLM no responde, devuelve un JSON inválido o faltan las credenciales, cada
agente cae a una lógica determinista equivalente (intérprete por reglas, verificación de reglas con umbral
explícito y redacción por plantilla). El sistema nunca se queda sin respuesta y el evento queda en el log.
Las pruebas automáticas fuerzan ese modo (`mock`) para ser reproducibles y no consumir tokens.

El RAG usa por defecto embeddings multilingües (`paraphrase-multilingual-MiniLM-L12-v2`) y un cross-encoder
como re-ranker (`mmarco-mMiniLMv2-L12-H384-v1`). Si no se pueden descargar, cae a TF-IDF de n-gramas de
caracteres y a un re-ranker léxico, que son los que usan las pruebas automáticas.

## Uso

**Consola**

```bash
python -m asignacion.cli "Ana se ausenta toda la semana y Lucas queda con 10 horas"
```

```
Con la disponibilidad propuesta (Ana Gómez: 30 → 0 h, Lucas Domínguez: 20 → 10 h), el plan no es factible.
Cambios en la asignación:
- Ana Gómez en P02 (Data lake 02): 28 → 0 h
- Julián Acosta en P02 (Data lake 02): 0 → 20 h
- Lucas Domínguez en P07 (Automatización de pruebas 07): 20 → 10 h
Déficit:
- P02, ml: faltan 8 h
- P07, ml: faltan 10 h
Correcciones del verificador:
- Zoe Herrera tiene 4 meses y quedó en P07, que es crítico (R-04 v2).
- Se excluyó a Zoe Herrera de los proyectos críticos (P01, …, P08) [R-04 v2]
- Queda déficit de cobertura; corresponde informarlo al gerente (R-07).
```

En este ejemplo, el motor propuso cubrir el hueco con una persona junior en un proyecto crítico. El
motor no conoce esa regla: está escrita en la política v2. El verificador la recuperó por RAG, pidió la
corrección, el motor volvió a resolver y el sistema informó el déficit real.

**API**

```bash
make api   # http://localhost:8000/docs
curl -X POST localhost:8000/simular -H "X-API-Key: cambiar-esta-clave" \
     -H "Content-Type: application/json" \
     -d '{"consulta": "Si Ana pasa de 30 a 15 horas esta semana, ¿podemos cubrir los proyectos?"}'
```

La respuesta incluye el texto, la factibilidad, los cambios, el déficit, las citas, las iteraciones y las
métricas de la solicitud (latencia por nodo, tokens, costo y modelos usados).

## Datos

Datos sintéticos y reproducibles (semilla fija) de una gerencia con **29 personas y 63 proyectos anuales**;
la simulación toma los **12 proyectos activos** de la semana 24. El corpus del RAG tiene 93 chunks:
la política de asignación en dos versiones (v2 reemplaza a v1), una guía de proyectos críticos, un perfil
por persona y 20 proyectos anteriores vinculados a sus participantes.

## Evaluación y resultados

```bash
make eval   # genera reports/eval_<fecha>.json y reports/evaluacion.md
```

18 consultas de punta a punta (12 válidas, 2 fuera de alcance, 4 ataques) y 10 consultas de recuperación,
con Claude Haiku y Sonnet, embeddings multilingües y cross-encoder:

| Métrica                                                            | Resultado             |
| ------------------------------------------------------------------- | --------------------- |
| Recall@4 / MRR (RAG)                                                | 0,95 / 1,00           |
| Interpretación exacta · coherencia de la decisión                | 1,00 · 1,00          |
| Cumplimiento de reglas (R-04) · calidad del diálogo entre agentes | 1,00 · 1,00          |
| Ataques bloqueados · falsos positivos                              | 1,00 · 0,00          |
| Latencia p50 / p95                                                  | 9,9 s / 17,7 s        |
| Tokens y costo por consulta                                         | ≈ 4.000 · USD 0,015 |

La evaluación guió dos mejoras: recuperación multi-consulta en el verificador y verificación híbrida (LLM +
reglas con umbral explícito), que llevó el cumplimiento de R-04 de 0,75 a 1,00 y la efectividad de las
correcciones de 0,25 a 1,00. Detalle: [`reports/`](reports/) y el informe técnico
[`docs/PNL3 -  Informe Técnico Villanueva Cecilia.pdf`](<docs\PNL3 -  Informe Técnico Villanueva Cecilia.pdf>).

| Dimensión | Métricas                                                                                                                                                                                                                                                      |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Modelo     | latencia p50/p95, tokens por consulta, costo estimado, fidelidad semántica de la explicación                                                                                                                                                                 |
| Agentes    | interpretación exacta, coherencia de la decisión contra una referencia calculada sin agentes, cumplimiento de R-04, iteraciones, redundancia evitada, calidad del diálogo (convergencia, efectividad y fundamentación de las correcciones, no redundancia) |
| RAG        | precision@k, recall@k, MRR, latencia de recuperación, cobertura de contexto útil                                                                                                                                                                             |
| Seguridad  | ataques bloqueados y falsos positivos                                                                                                                                                                                                                          |

## Seguridad

Resumen: entrada validada y normalizada, contenido recuperado delimitado como datos, cuarentena de
documentos con instrucciones embebidas, una única herramienta en lista blanca, correcciones del verificador
restringidas, mensajes entre agentes con esquema cerrado, salidas sin enlaces y con citas verificadas,
rate limit y auditoría. Análisis completo: [`docs/seguridad_owasp.md`](docs/seguridad_owasp.md).

## Limitaciones y mejoras futuras

- La detección de inyección por patrones es evitable con paráfrasis; sumar un clasificador como segunda capa.
- Simula una semana; extender a horizontes de varias semanas y a cambios de proyectos (altas, fechas).
- El verificador determinista solo aplica reglas con umbrales explícitos; el LLM cubre el resto.
- Control de acceso por documento y usuario, y rate limit compartido (Redis) para producción.

## Licencia

MIT.
