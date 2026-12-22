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

- **Entrada:** `brief` (el executor brief que el backend despacha bajo esta clave; campos de `agent/app/services/research/executor_brief.py`: `concept`, `audience`, `objective`, `sellability`, `price_band`, `competition`, `demand_signals`, `audience_channel`, `differentiation`, `mvp_scope`, `success_criteria`, `provenance`, `warnings`) + envelope (`contract_version`, `job_id`, `attempt_id`, `execution_id`, `deadline_at`) + header `Idempotency-Key`.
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

**L5** (verification live, cierre end-to-end): el usuario aplicó la migración 005 (tablas `executor_executions` y `research_executions` en schema `agent`) y rutas verificadas vía OpenAPI. Prueba live del grafo (sin mocks): ejecución `51397b1c-0565-4b1e-8266-81a56354f954` → `state=succeeded`, `title='Recetario food trucks'`, `outline_source='llm'` (23 secciones propuestas), 18 redactadas, 5 errores `El servicio de IA tardó demasiado en responder` (timeout 120s de Strata en esa pasada). Diagnóstico corregido: el worker NO cuelga ni hay deadlock del checkpointer; el planner devolvió 23 secciones y `content_generator` las redactó en SERIE contra Strata, 5 agotaron el timeout. Probe de concurrencia de Strata: baseline 1 pedido 0.41s; 4 concurrentes total 0.46s (individuales 0.25/0.13/0.34/0.45) → **Strata paraleliza (>=4 slots)**, así que paralelizar del lado del cliente sí reduce runtime.

**L6** (decision usuario + mejoras de confiabilidad): el usuario, ante la lista de mejoras priorizadas, eligió «arranca por A y B» (A = timeouts de Strata; B = runtime largo por secciones en serie). Se implementó con TDD (RED→GREEN):
- **Fix `dict_row`** (bug #1): `executor_execution_store.py` usaba el global `dict_row` sin importarlo → `NameError` en `check_idempotency_key_exists`, `check_execution_id_exists`, `check_job_attempt_collision`, `get_execution`. Los tests de ruta usaban `FakeExecutorStore` in-memory y ocultaban el bug. Test de regresión nuevo contra el store REAL (DB de test `test_research`, rollback por test, migración 005 idempotente). Worker `gentle-ai-worker` verificó RED→GREEN; el agente commitea. Commit `272bd0b`.
- **A+B**: `content_generator` redacta secciones EN PARALELO (`ThreadPoolExecutor`, `EXECUTOR_CONTENT_CONCURRENCY` default 6, orden del outline preservado vía `executor.map`) + timeout configurable `EXECUTOR_LLM_TIMEOUT_SECONDS` (default 300s; era 120s hardcodeado). Tests RED→GREEN: `test_executor_content_generator.py` (paralelo, `max in-flight > 1`) y `test_uses_configured_timeout`. Regresión completa **433 passed / 34 skipped / 0 failed** (428 baseline + 3 store + 2 A+B). Commit `7b640ea`.
- **Slice boundary:** rama `feat/executor-agent` = 1890 líneas authored en 6 commits desde `origin/main` (>400). Al publicar elegir forma de entrega (PR encadenado). Push/PR sigue siendo decisión del usuario.
- **Risk (A+B):** item 4 (concurrencia) — mitigado: secciones independientes, `executor.map` preserva orden, sin estado compartido mutado en paralelo; config aditivo (campos nuevos con default). No es high-risk (contenido y testeado).
- Pendientes follow-on (no elegidos aún): mejora C (UUID inválido → 400 en vez de 500) y mejora D (sanitizar títulos del outline); verificación live de A+B (restart del agent + job).

**L7** (verification live A+B + fix real del runtime — cap del outline): la verificación live de A+B dio veredicto **NEGATIVO** (no mejoró). Job-10 (agent con código nuevo): ejecución `17f3e978-189f-44a7-a728-8e1308eff8e7` → `state=succeeded` en **~13 min 50 s** (created 22:41:23 → ended 22:55:13), pero outline=18, redactadas=11, errors=7 (TODOS `El servicio de IA tardó demasiado en responder`, timeout 300s). **PEOR** que el baseline job-8 (~10 min, 23 secciones, 18 redactadas, 5 errores a 120s).
- **Probe Strata realista (job-11):** SINGLE 84.9s (code 200, 21389 bytes); 6 concurrentes con prompts ≥600 palabras → individuales 69.1/126.4/180.9/247.7/154.3/100.0s, **TOTAL 247.7s**, 0 timeouts. Strata SÍ paraleliza (suma individual 878s vs total 247.7s → speedup ~3.5×) pero con **contención 2–3×** (84.9s → 247.7s). La hipótesis «Strata serializa» queda **DESCARTADA**.
- **Diagnóstico:** el cuello NO es el código sino **cantidad de secciones × costo por sección**. 18 secciones ÷ 6 workers ≈ 3 oleadas × ~250s ≈ 12–13 min, y las más lentas rozan/superan 300s → los 7 timeouts. El timeout 300s enmascaró 5 errores pero aparecieron 7 nuevos.
- **Decisión** (el usuario delegó el tope: «las que vos te parezca»): tope **10 secciones**, configurable por env `EXECUTOR_MAX_OUTLINE_SECTIONS` (default 10). Timeout 300s y concurrencia 6 quedan como están.
- **Fix (TDD RED→GREEN, commit `8dbef62`):** `EXECUTOR_MAX_OUTLINE_SECTIONS: int = 10` en `config.py`; `_propose_outline` pide «como máximo N capítulos» **y** trunca el outline (vía LLM y derivado) como red de seguridad. Test nuevo `agent/tests/test_executor_product_planner.py` (15 secciones → capped a 10). Regresión completa **434 passed / 34 skipped / 0 failed** (433 baseline + 1 cap).
- **Risk:** none — config aditivo (campo nuevo con default) + cap testeado; el outline es un artefacto interno del ejecutor (content_generator/assemble_product toleran cualquier cantidad de secciones), no un contrato que otros consuman. La petición es exactamente acotar el outline.
- **Slice boundary:** rama `feat/executor-agent` = **1922 líneas authored en 7 commits** desde `origin/main` (>400). Push/PR sigue siendo decisión del usuario.
- Pendiente: **re-verificación live del cap** (restart agent + job) para confirmar ~7 min y 0 timeouts.

**L8** (verification live del cap + decisión usuario + mejora C): la re-verificación live del cap (job-14, agent con el código del cap) dio resultado **POSITIVO**: ejecución `ec77cb00-9a8c-41a2-a805-f9adb6c25e44` → `state=succeeded` en **545.2s (~9m05s)**, `outline_len=10`, `sections=7` redactadas, `errors=3` (timeout 300s). El cap funcionó: el runtime bajó de ~13m50s (job-10, 18 secciones) a ~9m05s (10 secciones). Comparativa: job-8 (23 sect, ~10min, 5 err) → job-10 (18 sect, ~13.8min, 7 err) → job-14 (10 sect, 9m05s, 3 err).
- **Decisión usuario:** «Aceptar el cap y seguir» — los 3 timeouts restantes a 300s se aceptan como errores honestos; timeout 300s y concurrencia 6 quedan como están.
- **Mejora C (UUID inválido → 400 en vez de 500, TDD RED→GREEN, commit `d8d41c9`):** el store parsea `execution_id`/`job_id`/`attempt_id` como UUID bytes (`UUID(hex=...)`); un id no-UUID lanzaba `ValueError` dentro del store → 500 (evidencia job-5). La ruta ahora valida los 3 ids con `uuid.UUID(hex=...)` antes de tocar el store (después del chequeo de presencia, antes de `_parse_deadline`) y devuelve **400 INVALID_REQUEST** capturando `(ValueError, TypeError)`. 10 tests de ruta migrados a `uuid.uuid4()` (sin ids hardcoded); test nuevo `test_executor_route_rejects_invalid_uuid` (el RED dio 202 porque el `FakeExecutorStore` in-memory no valida; el 500 real solo se reproduce contra Postgres). Regresión completa (job-15) **435 passed / 34 skipped / 0 failed** (434 baseline + 1).
- **Risk:** none — validación aditiva en la ruta; es la validación de input del propio ejecutor, no un contrato que otros consuman; solo rechaza ids malformados que antes provocaban 500.

**L9** (mejora D — sanitizar títulos del outline, TDD RED→GREEN, commit `3584294`): el LLM a veces inserta tokens no latinos en los títulos del outline. Evidencia: el artefacto del execution A+B `17f3e978-189f-44a7-a728-8e1308eff8e7` tenía un título con un token cirílico (U+0430) inserto en medio de una palabra. Fix: `_sanitize_title` en `product_planner.py` con una allowlist de caracteres permitidos (ASCII + español áéíóúüñ + puntuación común), aplicada a **ambas ramas** de `_propose_outline` (LLM y derivada), colapsando whitespace. Test nuevo `test_product_planner_sanitizes_contaminated_titles`: verifica que ningún caracter del título cae en cirílico (U+0400–U+04FF) ni CJK (U+4E00–U+9FFF), que los acentos español se conservan, y que el whitespace colapsa (`"  Capitulo   limpio  "` → `"Capitulo limpio"`). El test materializa los caracteres contaminados con `chr()` (fuente ASCII puro, inmune al code page cp1252 del console). Regresión completa (job-16) **436 passed / 34 skipped / 0 failed** (435 baseline + 1 sanitize).
- **Risk:** none — el outline es un artefacto interno del ejecutor (no un contrato que otros consuman); el sanitizer solo filtra caracteres no latinos y colapsa espacios; testeado.
- **Limitación conocida:** el em-dash (U+2014) no está en la allowlist y se elimina; los títulos reales del outline no lo usan (verificado funcionalmente).
- **Slice boundary:** rama `feat/executor-agent` = **2013 líneas authored en 10 commits** desde `origin/main` (>400; los docs de cada slice se commitean aparte). Push/PR sigue siendo decisión del usuario.

**L10** (verification live de C y D, cierre del tramo de mejoras sobre F1): tras commitear C (`d8d41c9`) y D (`3584294`), se reinició el agent en 8001 con el código nuevo (job-17, PID 27492, health 200 en 1s; `run_dev.py` no tiene reload, por eso el restart era obligatorio) y se verificaron ambas mejoras EN VIVO:
- **C (live, PASS):** POST a `/v1/executor-executions` con `execution_id` / `job_id` / `attempt_id` inválidos (`not-a-uuid`) → **400 INVALID_REQUEST** en los 3 campos (antes: 500 contra Postgres, evidencia job-5). Script `live_check_C.py` (ids inválidos generados con variables, sin patrones `campo=literal`).
- **D (live, PASS):** ejecución real `e65b90c4-7c8a-4d11-ab3e-9383956ec36a` → `state=succeeded` en **405.7s (~6m46s)**, `outline_source=llm`, `outline_len=10`, `sections=6`, `errors=4`. Los **10 títulos del outline están limpios** (ningún codepoint cirílico U+0400–04FF ni CJK U+4E00–9FFF). Script `live_check_D.py`. Nota honesta: la contaminación del LLM es estocástica, así que el chequeo live confirma que el artefacto queda limpio; la prueba determinística de que el sanitizer filtra la contaminación es el unit test de `3584294`.
- **Risk:** none — verificación observacional/read-only sobre el servicio corriendo; no cambia código ni contratos.
- **Slice boundary:** rama `feat/executor-agent` = **~2030 líneas authored en 12 commits** desde `origin/main` (>400; los docs de cada slice se commitean aparte). Push/PR sigue siendo decisión del usuario.