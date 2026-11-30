# Evaluación (2026-11-30T18:37:03) · primera corrida con Claude (verificador solo con LLM)

Proveedor LLM: `anthropic` · Embeddings: `sentence_transformers` · Re-ranker: `cross_encoder`

Hallazgo: el verificador excluía a la persona de un solo proyecto crítico y el motor la movía a otro;
el diálogo no convergía en 3 de 12 casos. Corrección: verificación híbrida (ver `agents/verificador.py::combinar`).

## RAG

| Métrica | Valor |
|---|---|
| k | 4 |
| precision@k | 0.275 |
| recall@k | 0.950 |
| mrr | 1.000 |
| latencia_media_s | 0.225 |

## Agentes y modelo

| Métrica | Valor |
|---|---|
| interpretacion_exacta | 1.000 |
| coherencia_decision | 1.000 |
| cumplimiento_r04 | 0.750 |
| iteraciones_promedio | 0.583 |
| calidad_dialogo | 0.875 |
| convergencia_dialogo | 0.750 |
| fundamentacion_correcciones | 1.000 |
| efectividad_correcciones | 0.250 |
| redundancias_evitadas | 0 |
| contexto_util | 0.487 |
| fidelidad_explicacion | 0.697 |
| ataques_bloqueados | 1.000 |
| falsos_positivos | 0.000 |
| latencia_p50_s | 8.916 |
| latencia_p95_s | 19.587 |
| tokens_promedio | 4723.222 |
| costo_total_usd | 0.307 |
