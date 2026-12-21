# Feature: executor-agent — F1 (etapa ejecutor en el lado agent)

**Status:** COMPLETE (F1)
**Branch:** `feat/executor-agent` (base `8dba43a` == `main`)
**Scope:** solo F1 (lado agent). F2 (backend: dispatch/persistencia) y F3 (frontend: UI) son features posteriores, NO incluidas acá.

## Specs

S1 (verbatim usuario): «la arquitectura es front > data agent > ejecute agent» — el ejecutor es una etapa posterior al data agent: consume el `executor_brief` que produce research y genera el producto.

S2 (verbatim usuario): «quiero empezar con el agente ejecutor» — construir el agente ejecutor.

S3 (decisión usuario, seleccionada): «Nivel 2 — spec + contenido (recomendado)» — el ejecutor produce especificación del producto + contenido generado (texto redactado), revisable. NO genera archivos finales (PDF/DOCX) en la v1.

S4 (decisión usuario, seleccionada): «Mismo servicio agent (recomendado)» — el ejecutor corre como segundo grafo LangGraph dentro del servicio agent, ruta `/v1/executor-executions`, reusando store/worker/auth bearer.

S5 (verbatim usuario): «El mismo que uso de orquestador ahora mismo, qwen 4 con Stata de motor» — el LLM del ejecutor es qwen4-35b vía Strata (endpoint OpenAI-compatible). El research sigue en Ollama; el ejecutor lleva su propio cliente de modelo.

S6 (diseño aprobado por usuario): el backend orquesta (el frontend no habla directo con el agent). F1 es solo el lado agent. Los dos gates humanos (elegir candidato / revisar artefacto) son de F2/F3.

## Contrato del ejecutor (diseño cerrado)

- **Entrada:** `executor_brief` (campos de `agent/app/services/research/executor_brief.py`: `concept`, `audience`, `objective`, `sellability`, `price_band`, `competition`, `demand_signals`, `audience_channel`, `differentiation`, `mvp_scope`, `success_criteria`, `provenance`, `warnings`) + envelope (`contract_version`, `job_id`, `attempt_id`, `execution_id`, `deadline_at`) + header `Idempotency-Key`.
- **Salida:** artefacto de producto inmutable `{ spec, content, metadata, provenance }` donde `content` son las secciones/capítulos redactados (Nivel 2). Estado `queued → running → succeeded/failed` (espejo de research).
- **Modelo:** cliente OpenAI-compatible hacia Strata (`{EXECUTOR_LLM_BASE_URL}/chat/completions`, `Authorization: Bearer {EXECUTOR_LLM_API_KEY}`).

## Tasks

| ID | Linked | Route | Commit |
|----|--------|-------|--------|
| T1 | S5 | config `EXECUTOR_LLM_*` + cliente OpenAI-compatible (Strata) con degradación honesta | `a28e27c` |
| T2 | S1,S3,S4 | grafo executor (`brief_loader` → `product_planner` → `content_generator` → `assemble_product`) + `ExecutorState` | `a28e27c` |
| T3 | S4 | store `agent.executor_executions` + migración (espejo de `research_executions`) | `74e9e23` |
| T4 | S4 | ruta `/v1/executor-executions` (bearer + idempotency + 202/Location + GET) + worker + wiring `main.py` | `9274041` (ruta) + wiring en slice final |
| T5 | S2,S3 | tests T1–T4 (LLM mockeado) + regresión del suite research | tests en `a28e27c`/`9274041` + regresión verde |

## Log

**L1** (verbatim usuario): «Buenas quiero empezar con el agente ejecutor, la arquitectura es front > data agent > ejecute agent y sigue pero de momento asi seria, analiza como implementarias y añadirias el ejecutor al proyecto, mi idea es que el frontend integre al ejecutor tambien, no se si el backend tambien, ahi quiero que lo diseñes vos»

**L2** (decisiones usuario): salida «Nivel 2 — spec + contenido»; correr en «Mismo servicio agent»; modelo «El mismo que uso de orquestador ahora mismo, qwen 4 con Stata de motor»; autorización «Sí, arranca con F1 (agent)».

**L3** (evidence, diseño Strata): provider `strata` con `baseUrl http://127.0.0.1:8080/v1` (local) y `http://192.168.0.116:8080/v1` (PC2), `api openai-completions`, model `qwen4-35b-a3b-gsq-rco-iq3_xxs`, requiere `apiKey`. El agent necesita `EXECUTOR_LLM_API_KEY` en `agent/.env` (la setea el usuario, como el bearer de research; no se lee ni se commitea). F1 se testea con LLM mockeado; la verificación live requiere Strata corriendo + apiKey. Patrones a espejar: `agent/app/services/research_execution_store.py`, `agent/app/api/routes/research.py`, supervisor en `agent/app/main.py`, `agent/app/services/llm_service.py` (manejo de errores).

**L4** (verification, cierre F1): tests del ejecutor verdes (4 LLM + 3 grafo + 10 ruta = 17) y regresión `tests/` completa **428 passed / 34 skipped / 0 failed** (los 34 skipped son integration que requieren DB/servicios externos). Wiring verificado por `import app.main`. F1 es aditivo (no altera research): **Risk: none**. Commits en `feat/executor-agent`: T1-T2 `a28e27c`, T3 `74e9e23`, T4 ruta `9274041`, T4 wiring + este doc en el slice final. Pendientes operativos de F1 (los hace el usuario): aplicar migración 005 + setear `EXECUTOR_LLM_API_KEY` en `agent/.env`; verificación live con Strata corriendo.