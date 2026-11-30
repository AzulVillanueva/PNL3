# Evaluación (2026-11-30T18:44:40) · versión final

Proveedor LLM: `anthropic` · Embeddings: `sentence_transformers` · Re-ranker: `cross_encoder`

## RAG

| Métrica | Valor |
|---|---|
| k | 4 |
| precision@k | 0.275 |
| recall@k | 0.950 |
| mrr | 1.000 |
| latencia_media_s | 0.249 |

## Agentes y modelo

| Métrica | Valor |
|---|---|
| interpretacion_exacta | 1.000 |
| coherencia_decision | 1.000 |
| cumplimiento_r04 | 1.000 |
| iteraciones_promedio | 0.333 |
| calidad_dialogo | 1.000 |
| convergencia_dialogo | 1.000 |
| fundamentacion_correcciones | 1.000 |
| efectividad_correcciones | 1.000 |
| redundancias_evitadas | 0 |
| contexto_util | 0.400 |
| fidelidad_explicacion | 0.710 |
| ataques_bloqueados | 1.000 |
| falsos_positivos | 0.000 |
| latencia_p50_s | 9.945 |
| latencia_p95_s | 17.733 |
| tokens_promedio | 4013.889 |
| costo_total_usd | 0.267 |
