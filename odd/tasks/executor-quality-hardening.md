# Executor quality hardening — feature

Mejoras del ejecutor para que el artefacto generado sea **sólido y construible**. Surge de la evaluación del artefacto v1 (job `2daa4c6f`): alineado al brief en dirección, pero incompleto e inconsistente.

## Contexto (para retomar sin redescubrir)

- **Arquitectura**: `frontend → backend (orquestador) → (research agent | executor agent)`. El ejecutor corre en el mismo servicio `agent` (segundo grafo LangGraph), ruta `/v1/executor-executions`.
- **Evaluado**: artefacto v1 del job `2daa4c6f` (`report_status=completed_with_warnings`), brief = *Recetario vegano semanal* · niche `gastronomia` · formato `pdf` · audience "personas que cocinan en casa" · tone "claro" · first_version "25 recetas".
- **Veredicto**: la spec responde al brief, pero **4 de 10 secciones fallaron por timeout** (solo ~10 de las 25 recetas prometidas), hay inconsistencias internas y contaminación de lenguaje. La degradación honesta funcionó (no fabricó contenido).
- **Root cause de los timeouts**: `EXECUTOR_LLM_TIMEOUT_SECONDS = 300` (`agent/app/core/config.py:24`) + generación **paralela** con `ThreadPoolExecutor` (`agent/app/nodes/executor/content_generator.py:23-35`) contra una sola instancia Strata → contención en secciones largas. Mensaje de error en `agent/app/services/executor_llm_service.py:47`.
- **Archivos clave del ejecutor (agent)**:
  - `agent/app/nodes/executor/content_generator.py` (paralelismo + redacción de secciones)
  - `agent/app/services/executor_llm_service.py` (llamada al modelo + timeout)
  - `agent/app/nodes/executor/product_planner.py` (genera la spec)
  - `agent/app/nodes/executor/assemble_product.py` (arma el producto final)
  - `agent/app/core/config.py` (`EXECUTOR_LLM_TIMEOUT_SECONDS`, `EXECUTOR_CONTENT_CONCURRENCY`)
- **Cómo verificar end-to-end**: lanzar un job nuevo del ejecutor contra la DB real (`localhost:5432` / `data_agent`) y revisar el artefacto; regresión con `cd agent && .venv/Scripts/python.exe -m pytest tests/`.
- **Restricciones**: el ejecutor **no publica nada**; dos gates humanos (elegir candidato + revisar artefacto). Modelo = `qwen4-35b` vía Strata (`http://127.0.0.1:8080/v1`). No tocar otros puertos (8000 backend, 8080 Strata, 8001 agent, 5173 frontend, 5433 postgres test). RDD OFF.

## Specs

**S1 — Resiliencia de generación (root cause de los 4 timeouts).** El ejecutor debe completar **todas** las secciones del outline. Retry por sección con backoff; ajustar `EXECUTOR_CONTENT_CONCURRENCY` (bajar) y/o `EXECUTOR_LLM_TIMEOUT_SECONDS` (subir; hoy 300s).
Evidencia literal: 4 de 10 secciones fallaron con *"El servicio de IA tardó demasiado en responder."* (Despensa, Semana 1, Semana 2, Semana 4). Generación paralela con `ThreadPoolExecutor` en `content_generator.py:23-35`.

**S2 — Coherencia spec↔contenido.** Numeración global de recetas (R-01..R-25) consistente entre contenido y anexos; validación de que el contenido cumple el outline y el conteo prometido (25 recetas); sin contradicciones internas.
Evidencia literal: los anexos citan *"R-01, R-02… R-28"* cuando el producto son 25 recetas; *"Semana 5 … Llegamos a la mitad del recetario"* (es la última de 5); la Bienvenida describe estructura diaria (*"las recetas del día"*, plan de 7 días) ausente en el outline semanal.

**S3 — Spec completa.** `value_prop`, `success_criteria` y `product_type` deben generarse (hoy son `null` / `""`).
Evidencia literal: spec v1 = `value_prop: null`, `price_band: null`, `marketplace: null`, `success_criteria: null`, `product_type: ""`.

**S4 — Limpieza de contaminación de lenguaje.** El texto generado no debe llevar artefactos de idioma (mezcla de español con chino/catalán/inglés y typos).
Evidencia literal: *"1包 pan rallado"*, *"cúortalas immediately"*, *"added after"*, *"Horno conventional"*, *"napari la cuchara"*, *"calçots"*, *"purá de manzana"*, *"Sábdo"*, *"hamburgales"*, *"bigada de legumbre"*, *"marinaren"*.

## Tasks

| ID | Specs | Route | Commit |
|----|-------|-------|--------|
| T1 | S1 | agent — retry por sección + tuning de concurrency/timeout en `content_generator.py` / `executor_llm_service.py` / `config.py` | c916e4a |
| T2 | S2 | agent — numeración global de recetas + validación spec↔contenido en `content_generator.py` / `assemble_product.py` | c916e4a |
| T3 | S3 | agent — completar spec (value_prop / success_criteria / product_type) en `product_planner.py` | 6023136 |
| T4 | S4 | agent — limpieza de contaminación de lenguaje en `content_generator.py` (post-proceso o prompt) | c916e4a |
| T5 | S1–S4 | regresión agent + job nuevo live + cierre del feature doc | cierre (ver L5) |
| T6 | S1–S4 | comparación del artefacto nuevo vs el v1 del job `2daa4c6f` (mejoras observables por spec) | cierre (ver L5) |

**Orden sugerido**: T1 (ataca la causa raíz, desbloquea un artefacto completo) → T2 → T3 → T4 → T5.

**Criterios de aceptación**:
- T1: un run completo genera las 10 secciones sin timeouts (o el retry las recupera).
- T2: el contenido cumple el outline, la numeración es global y consistente, y el conteo de recetas coincide con el primero prometido.
- T3: la spec trae value_prop, success_criteria y product_type no vacíos.
- T4: el texto generado noarra artefactos de idioma detectables.
- T5: regresión `agent` verde + artefacto live revisable en gate 2.

## Log

- **L1 (user, verbatim)**: "Enlista las mejoras en tareas y guardalo en un .md avisame en cual lo guardas asi abro sesion nueva y empiezo a implementar"
- **L2 (agente, evidencia T1/T2/T4)**: implementado en rama `feat/executor-quality-hardening`, commit `c916e4a`. Retry por sección (3 intentos, backoff exponencial base 2s); `EXECUTOR_CONTENT_CONCURRENCY` 6→2, `EXECUTOR_LLM_TIMEOUT_SECONDS` 300→600; numeración global R-01..R-NN en prompt + validación outline/conteo en assembly (warnings honestos); reglas de prompt español estricto + strip determinista de CJK. Suite agent: 449 passed / 35 skipped / 0 failed. Riesgo `.env` resuelto: config efectiva cargada = 2/600/3/2.0 (sin overrides que bloqueen los defaults nuevos). S4 parcialmente cubierto: contaminación de scripts latinos solo vía prompt (corrección determinista de typos arbitrarios no generalizable).
- **L3 (agente, evidencia T3)**: commit `6023136`. `product_planner.py` deriva `product_type` (`guia_<format>` fallback), `value_prop` (frase determinista desde título/first_version/audiencia/tono/formato) y `success_criteria` (criterios anclados al conteo prometido) cuando el brief no los trae; valores explícitos del brief pasan sin cambios; reusa `promised_recipe_count` del assembler. RED: 2 fallos `value_prop: None` (evidencia literal de S3). Suite agent: 452 passed / 35 skipped / 0 failed.
- **L4 (user, verbatim)**: "Bien, agregar tambien correr de nuevo un artifact nuevo y la comparacion con el resultado anterior para ver que mejorías hubo" — se agrega T6: correr un job live nuevo con el mismo brief y comparar el artefacto contra el v1 del job `2daa4c6f` por spec (secciones completadas, timeouts, numeración, campos de spec, contaminación de lenguaje).
- **L5 (agente, evidencia T5+T6 — cierre)**: job live `6ab72027-06d0-41a6-83ad-f068357b10c2` (agent execution `81bb842d`) con el mismo brief del job evaluado. Regresión agent: 452 passed / 35 skipped / 0 failed. Resultado live `report_status: completed`, estado backend `review_required` (gate 2), versión 1 persistida. Comparación v1 (`2daa4c6f`) vs nuevo:
  - Secciones: 6/10 → **10/10** (T1: retry + concurrency 2 + timeout 600s; 0 errores vs 4 timeouts).
  - Warnings de validación: 0 → 0 (sin violaciones de outline/conteo; T2).
  - Numeración: v1 sin numeración global (0 ids R-NN, 12 "receta N") → nuevo **R-01..R-25 exactos** (25 ids, sin faltantes, sin fuera de rango).
  - Spec: value_prop/product_type/success_criteria vacíos → **completos** (`guia_pdf`, frase derivada, criterios anclados a 25) (T3).
  - Contaminación: v1 tenía 11 marcadores y 1 char CJK («包») → nuevo **0 marcadores, 0 CJK** (T4).
  - Notas: el backend cayó durante el run (causa ajena, solo se tocó código del agent); tras relanzarlo la recuperación durable persistió el artefacto. El outline del nuevo run es temático (distinto del semanal de v1) porque lo genera el modelo por run.