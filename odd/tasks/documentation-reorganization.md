# ODD Task: Documentation Reorganization v1 (Corrected)

**Task ID**: `documentation-reorganization`  
**Date**: 2026-12-05  
**Branch**: docs-reorg  
**Delivery**: spec-only; implementation via parent or delegated writer  
**Test runner**: hash verification (SHA-256), link validation post-move  

---

## Request (Log L1 verbatim)

> Luna, revisé tu propuesta final y la apruebo. Te autorizo a ejecutar la reorganización documental completa según el criterio que definiste. Tenés autonomía para resolver las colisiones de nombres, elegir nombres distintivos cuando sea necesario, definir los índices y actualizar las referencias. Priorizá la coherencia de la estructura, la conservación del contenido y la integridad de los enlaces. Mantené todas las restricciones de seguridad acordadas: no eliminar documentos, no sobrescribir archivos, no modificar código, tests, configuraciones, datos ni entornos, y no realizar operaciones Git destructivas o de publicación. No te limites a los movimientos de la primera propuesta: ejecutá la organización integral que acabás de diseñar, incluyendo los documentos de análisis y benchmarks que consideraste pertinentes. Si encontrás un conflicto que no puedas resolver sin riesgo de pérdida o alteración de información, detenete en ese punto y consultame. Al finalizar, verificá toda la estructura y entregame un informe completo de los movimientos, modificaciones, referencias actualizadas, problemas encontrados y tareas pendientes.

---

## Specs: Exact Observed State (parent baseline)

### Archivos Markdown observados fuera de archive/agent

| Ruta | Tamaño | Observación |
|------|--------|-------------|
| `agent/auditoria_tests_2026-12-05.md` | — | Componente acoplado; no mover |
| `agent/RESEARCH_WORKFLOW.md` | — | Componente acoplado; no mover |
| `agent/searxng-api-results.md` | — | Searxng específico; no mover |
| `agent/searxng-evaluation-results.md` | — | Searxng específico; no mover |
| `agent/searxng-final-diagnosis.md` | — | Searxng específico; no mover |
| `agent/trailsearch-install/*.md` (5 directos + COMERCIAL_RESEARCH_RESULTS) | — | Instalación independiente; no mover |
| `AUDIT_FINDINGS.md` (raíz) | — | Auditoría raíz; se permiten actualizaciones de referencias a paths movidos |
| `IMPLEMENTATION_PLAN.md` (raíz) | — | Plan raíz; se permiten actualizaciones de referencias a paths movidos |
| `QWEN.md` (raíz) | — | Guías Qwen; permitido actualizar referencias a docs movidos |
| `README.md` (raíz) | — | README usuario-modificado preexistente; NO editar |
| `docs/ai-context/*.md` (8 raíz: 8 .md + research subcarpeta 5 .md + sessions/*); INDEX.md existente que vincula todos los docs contextuales | — | Contexto docs; mover archivos seleccionados, actualizar referencias internas tras movimiento |
| `docs/ai-model-benchmark/README.md` + qwen35-9b (4) + qwen4-35b (2) | — | Benchmarks AI; mover todo con estructura de subcarpeta preservada |
| `frontend/README.md` | — | Frontend específico; no tocar |
| `memory/*.md` (4 docs: FINDINGS.md, METRICS_ANALYSIS.md, METRICS_DISCARDED_COUNTING.md, VALIDATION_REPORT.md) | — | Memoria; mover documentos seleccionados con renombre distintivo |
| `research/AUDIT_STATUS.md` (4581 bytes) + `FINDINGS.md` (5356 bytes) | — | Raíz research; mover con renombre distintivo, DIFERENTES de workflow variants |

### Colisiones confirmadas y tamaños

| Archivo A (ruta actual, tamaño) | Archivo B (ruta actual, tamaño) | Resolución |
|---------------------------------|----------------------------------|------------|
| `docs/ai-context/METRICS_ANALYSIS.md` (11784 bytes) | `memory/METRICS_ANALYSIS.md` (11784 bytes) | Byte-identicos; renomear ambos con sufijos _CONTEXT y _MEMORY |
| `docs/ai-context/research/FINDINGS.md` (7883 bytes) | `research/FINDINGS.md` (5356 bytes) | DIFERENTES; renomear WORKFLOW_FINDINGS vs RESEARCH_RUN_DIAGNOSTIC_FINDINGS |
| `docs/ai-context/METRICS_DISCARDED_COUNTING.md` — **NO EXISTE** | | Corregir: no mover desde docs/ai-context/ |
| `memory/METRICS_DISCARDED_COUNTING.md` (12245 bytes) | — | Mover a analysis con nombre distintivo |
| `memory/VALIDATION_REPORT.md` (11827 bytes) | — | Mover a analysis con nombre distintivo |

**Nota importante**: El spec original incorrectamente listaba `docs/ai-context/METRICS_DISCARDED_COUNTING.md` como existente. El archivo real está en `memory/METRICS_DISCARDED_COUNTING.md` (12245 bytes).

### Referencias rotas preexistentes (no silenciosamente corregir historicidad)

| Archivo | Línea | Target roto | Acción |
|---------|-------|-------------|--------|
| `docs/ai-context/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md` | 16 | `project/DOC_SYSTEM_INIT.md` | NO FABRICAR; dejar histórico; mover documento a docs/archive/sessions sin corrección del target |

---

## Movimientos Propuestos (selección exacta)

### Categoría P1: Docs de Proyecto y Arquitectura (3 archivos)

| Actual | Nuevo | Acción |
|--------|-------|--------|
| `docs/ai-context/PROJECT_OVERVIEW.md` | `docs/project/PROJECT_OVERVIEW.md` | MOVER |
| `docs/ai-context/ARCHITECTURE.md` | `docs/project/ARCHITECTURE.md` | MOVER |
| `docs/ai-context/DECISIONS.md` | `docs/project/DECISIONS.md` | MOVER |

### Categoría R2: Research Workflow y Análisis (5 archivos)

| Actual | Nuevo | Acción |
|--------|-------|--------|
| `docs/ai-context/research/AUDIT_STATUS.md` | `docs/research/WORKFLOW_AUDIT_STATUS.md` | MOVER + RENOMBRAR |
| `docs/ai-context/research/FINDINGS.md` | `docs/research/WORKFLOW_FINDINGS.md` | MOVER + RENOMBRAR |
| `docs/ai-context/research/DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md` | `docs/research/DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md` | MOVER (sin renombre, nombre ya distintivo) |
| `docs/ai-context/research/EXPERIMENT_01_PROBLEMS_QUERIES.md` | `docs/research/EXPERIMENT_01_PROBLEMS_QUERIES.md` | MOVER |
| `docs/ai-context/FASE_1_EXPERIMENTOS.md` | `docs/evaluations/FASE_1_EXPERIMENTOS.md` | MOVER (experiments como evaluación) |

**Nota**: `docs/ai-context/research/WORKER_FILTER_FIX.md` se **deja donde está**; no se mueve. Nuevo índice en docs/research/INDEX la referencia desde su ruta actual.

**Root research files (separado de Category E3)**:
- `research/AUDIT_STATUS.md` (4581 bytes) → `docs/analysis/AUDIT_STATUS_RESEARCH_RUN.md` con sufijo _RESEARCH_RUN
- `research/FINDINGS.md` (5356 bytes) → `docs/analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md` con nombre distintivo; DIFERENTE de `docs/ai-context/research/FINDINGS.md` (7883 bytes)

### Categoría E3: Evaluaciones y Análisis de Métricas (6 archivos)

| Actual | Nuevo | Acción |
|--------|-------|--------|
| `docs/ai-context/EVALUATION_GUIDE.md` | `docs/evaluations/EVALUATION_GUIDE.md` | MOVER |
| `docs/ai-context/EVALUATION_RESULTS.md` | `docs/evaluations/EVALUATION_RESULTS_2026-12-04.md` | MOVER + RENOMBRAR con fecha |
| `docs/ai-context/METRICS_ANALYSIS.md` | `docs/analysis/METRICS_ANALYSIS_CONTEXT.md` | MOVER + RENOMBRAR (CONTEXT = docs/ai-context/original) |
| `memory/METRICS_ANALYSIS.md` | `docs/analysis/METRICS_ANALYSIS_MEMORY.md` | MOVER + RENOMBRAR (MEMORY = historical memory metrics) |
| `memory/METRICS_DISCARDED_COUNTING.md` | `docs/analysis/METRICS_DISCARDED_COUNTING.md` | MOVER desde memory/ (nombre distintivo conservado) |
| `memory/VALIDATION_REPORT.md` | `docs/analysis/VALIDATION_REPORT.md` | MOVER (nombre ya distintivo; sin sufijo adicional) |

### Categoría B4: Benchmarks de Modelos AI y Historial (7 archivos benchmarks + 26 archive)

| Actual | Nuevo | Acción |
|--------|-------|--------|
| `docs/ai-model-benchmark/README.md` | `docs/benchmarks/README_MODEL_BENCHMARKS.md` | MOVER + RENOMBRAR |
| `docs/ai-model-benchmark/qwen35-9b/test-01-research-audit.md` | `docs/benchmarks/qwen35-9b/test-01-research-audit.md` | MOVER (preservar subdir) |
| `docs/ai-model-benchmark/qwen35-9b/test-02-debugging.md` | `docs/benchmarks/qwen35-9b/test-02-debugging.md` | MOVER (preservar subdir) |
| `docs/ai-model-benchmark/qwen35-9b/test-03-agent-handoff-design.md` | `docs/benchmarks/qwen35-9b/test-03-agent-handoff-design.md` | MOVER (preservar subdir) |
| `docs/ai-model-benchmark/qwen35-9b/test-04-technical-problem-solving.md` | `docs/benchmarks/qwen35-9b/test-04-technical-problem-solving.md` | MOVER (preservar subdir) |
| `docs/ai-model-benchmark/qwen4-35b/test-01-research-audit.md` | `docs/benchmarks/qwen4-35b/test-01-research-audit.md` | MOVER (preservar subdir) |
| `docs/ai-model-benchmark/qwen4-35b/test-01-research-audit-optimized.md` | `docs/benchmarks/qwen4-35b/test-01-research-audit-optimized.md` | MOVER (preservar subdir) |

**Historial archive/agent**: Los 26 archivos existentes en `docs/archive/agent/*`, subdirs `output/`, `sessions/` permanecen sin cambios; no se mueven ni alteran.

**Sesiones archivadas**: `docs/ai-context/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md` → `docs/archive/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md` (archivar como histórico).

### Archivos NO MOVED (preservados por restricciones)

| Categoría | Archivos | Acción permitida |
|-----------|----------|------------------|
| Raíz no tocar | `README.md` | Preexistente usuario-modificado; NO editar en absoluto |
| Raíz con referencias actualizables | `QWEN.md`, `AUDIT_FINDINGS.md`, `IMPLEMENTATION_PLAN.md` | Permitido actualizar referencias a paths movidos (solo substitución de rutas, preservar resto del contenido) |
| Componente-coupled agent | `agent/RESEARCH_WORKFLOW.md`, `agent/auditoria_tests_2026-12-05.md` | Acoplamiento funcional; no mover |
| Searxng específica | `agent/searxng-api-results.md`, `agent/searxng-evaluation-results.md`, `agent/searxng-final-diagnosis.md` | Componente independiente; no mover |
| Trailsearch-install | `agent/trailsearch-install/*.md` (6 directos + subcarpeta COMERCIAL_RESEARCH_RESULTS) | Instalación propia con datos/env; no mover |
| Frontend | `frontend/README.md` | Documentación frontend específica; no tocar |
| Archive agent histórico | 26 archivos en `docs/archive/agent/*`, subdirs `output/`, `sessions/` | Sin cambios; no se mueven ni alteran |

---

## New Docs a Crear (permitido)

- `docs/index.md` — Índice central unificado para toda documentación reorganizada
- `docs/research/INDEX.md` — Índice de la sección research con referencias internas y enlaces a docs reorganizados (incluye referencia a WORKER_FILTER_FIX en su ruta actual `docs/ai-context/research/WORKER_FILTER_FIX.md`)
- `docs/evaluations/INDEX.md` — Índice de evaluaciones

---

## Allowed Edit Surfaces

### Paths explícitamente autorizados para modificar (lista completa, una línea por path):

**Task spec (archivo único de especificación)**:
- `odd/tasks/documentation-reorganization.md`

**Nuevos índices a crear (permitido, no existen actualmente)**:
- `docs/index.md` (índice central unificado para toda documentación reorganizada; absorberá/reemplazará contenido de índices existentes)
- `docs/research/INDEX.md` (índice research con refs internas + ref a WORKER_FILTER_FIX en ruta actual)
- `docs/evaluations/INDEX.md` (índice evaluaciones)

**Archivos fuente autorizados para mover (rutas originales → destinos nuevos; cada archivo fuente y destino está explícitamente autorizado)**:

*P1: Docs de Proyecto y Arquitectura (3 archivos)*
- `docs/ai-context/PROJECT_OVERVIEW.md` → `docs/project/PROJECT_OVERVIEW.md`
- `docs/ai-context/ARCHITECTURE.md` → `docs/project/ARCHITECTURE.md`
- `docs/ai-context/DECISIONS.md` → `docs/project/DECISIONS.md`

*R2: Research Workflow y Análisis (5 archivos)*
- `docs/ai-context/research/AUDIT_STATUS.md` → `docs/research/WORKFLOW_AUDIT_STATUS.md`
- `docs/ai-context/research/FINDINGS.md` → `docs/research/WORKFLOW_FINDINGS.md`
- `docs/ai-context/research/DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md` → `docs/research/DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md` (sin renombre, nombre ya distintivo)
- `docs/ai-context/research/EXPERIMENT_01_PROBLEMS_QUERIES.md` → `docs/research/EXPERIMENT_01_PROBLEMS_QUERIES.md`
- `docs/ai-context/FASE_1_EXPERIMENTOS.md` → `docs/evaluations/FASE_1_EXPERIMENTOS.md`

*E3: Evaluaciones y Análisis de Métricas (6 archivos)*
- `docs/ai-context/EVALUATION_GUIDE.md` → `docs/evaluations/EVALUATION_GUIDE.md`
- `docs/ai-context/EVALUATION_RESULTS.md` → `docs/evaluations/EVALUATION_RESULTS_2026-12-04.md`
- `docs/ai-context/METRICS_ANALYSIS.md` → `docs/analysis/METRICS_ANALYSIS_CONTEXT.md`
- `memory/METRICS_ANALYSIS.md` → `docs/analysis/METRICS_ANALYSIS_MEMORY.md`
- `memory/METRICS_DISCARDED_COUNTING.md` → `docs/analysis/METRICS_DISCARDED_COUNTING.md`
- `memory/VALIDATION_REPORT.md` → `docs/analysis/VALIDATION_REPORT.md`

*B4: Benchmarks de Modelos AI (7 archivos)*
- `docs/ai-model-benchmark/README.md` → `docs/benchmarks/README_MODEL_BENCHMARKS.md`
- `docs/ai-model-benchmark/qwen35-9b/test-01-research-audit.md` → `docs/benchmarks/qwen35-9b/test-01-research-audit.md`
- `docs/ai-model-benchmark/qwen35-9b/test-02-debugging.md` → `docs/benchmarks/qwen35-9b/test-02-debugging.md`
- `docs/ai-model-benchmark/qwen35-9b/test-03-agent-handoff-design.md` → `docs/benchmarks/qwen35-9b/test-03-agent-handoff-design.md`
- `docs/ai-model-benchmark/qwen35-9b/test-04-technical-problem-solving.md` → `docs/benchmarks/qwen35-9b/test-04-technical-problem-solving.md`
- `docs/ai-model-benchmark/qwen4-35b/test-01-research-audit.md` → `docs/benchmarks/qwen4-35b/test-01-research-audit.md`
- `docs/ai-model-benchmark/qwen4-35b/test-01-research-audit-optimized.md` → `docs/benchmarks/qwen4-35b/test-01-research-audit-optimized.md`

*Root research (2 archivos, separados de R2)*
- `research/AUDIT_STATUS.md` → `docs/analysis/AUDIT_STATUS_RESEARCH_RUN.md`
- `research/FINDINGS.md` → `docs/analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md`

*Sesión archivada (1 archivo)*
- `docs/ai-context/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md` → `docs/archive/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md`

**Índices existentes y archivos de referencia con actualizaciones de rutas permitidas (substitución de paths solo, preservar resto del contenido)**:
- `docs/ai-context/INDEX.md` (índice existente que vincula todos los docs contextuales; actualizar paths internos a nuevas ubicaciones O fusionar en nuevo `docs/index.md`; decidir antes de ejecución)
- `docs/archive/README.md` (nota índice para docs archivados; permitir actualizaciones si se requiere reflejar nuevos paths; user decision: incluir si necesita update o dejar intacto)
- `QWEN.md` (guías Qwen; actualizar referencias a docs movidos)
- `AUDIT_FINDINGS.md` (contiene refs obsoletas a `docs/ai-context/*`, `memory/*`; actualizar paths obligatoriamente para enlaces válidos)
- `IMPLEMENTATION_PLAN.md` (contiene refs obsoletas a `docs/ai-context/*`, `memory/*`; actualizar paths obligatoriamente para enlaces válidos)

**Archivos NO editar bajo ninguna condición (restricciones explícitas)**:
- `README.md` (raíz, preexistente usuario-modificado; NO editar en absoluto)
- 26 archivos históricos en `docs/archive/agent/*`, subdirs `output/`, `sessions/`; sin cambios, no se mueven ni alteran
- Todos los archivos `.md` fuera de paths autorizados arriba
- Todos los archivos `*.py`, `*.json`, `*.atl`, configuraciones, datos, entornos fuera de docs/

**Restricciones sobre tipos de contenido permitidos actualizar**:
- SOLO referencias a rutas Markdown en archivos .md; NADA de código, tests, configuraciones, datos, entornos
- Actualizaciones son SOLO substitución de paths obsoletos por nuevos paths válidos; preservar todo el resto del contenido byte-for-byte
- NUNCA borrar o reescribir contenido más allá de lo estrictamente necesario para actualizar links rotos
- Tarea writer VERIFICA todos los links internos y path prose que se rompen por movimientos
- DECISIÓN EXPLÍCITA necesaria sobre `docs/ai-context/INDEX.md`: fusionar, mover, o mantener sin cambios; no asumir sin autorización del parent

---

## Tareas (T1..T7, una línea cada S#, ruta, estado, evidencia)

**S#**: secuencia observable; **ruta**: path destino final; **estado**: planificado/verificado; **evidencia**: hash/link post-verificación.

| Tarea | S# | Ruta | Estado | Evidencia |
|-------|-----|------|--------|-----------|
| **T1** Crear directorios nuevos y transferir docs contextos | D1-6 | `docs/project/`, `docs/research/`, `docs/evaluations/`, `docs/analysis/`, `docs/benchmarks/qwen35-9b/`, `docs/benchmarks/qwen4-35b/` | Planificado | mkdir -p ejecutará; verificar ls -la docs/ |
| **T1** | D1-7 | `docs/archive/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md` (from ai-context/sessions) | Planificado | mv con hash pre/post verificado |
| **T1** | D1-8 | Crear `docs/index.md`, `docs/research/INDEX.md`, `docs/evaluations/INDEX.md` | Planificado | Crear índices nuevos |
| **T2** Mover docs de project/arquitectura (3 archivos) | D2-1 | `docs/project/PROJECT_OVERVIEW.md` | Planificado | sha256sum source == dest |
| **T2** | D2-2 | `docs/project/ARCHITECTURE.md` | Planificado | sha256sum source == dest |
| **T2** | D2-3 | `docs/project/DECISIONS.md` | Planificado | sha256sum source == dest |
| **T3** Mover docs de research/workflow (5 archivos total) | D3-1 | `docs/research/WORKFLOW_AUDIT_STATUS.md` (from ai-context/research/AUDIT_STATUS.md) | Planificado | rename + hash verify |
| **T3** | D3-2 | `docs/research/WORKFLOW_FINDINGS.md` (from ai-context/research/FINDINGS.md) | Planificado | rename + hash verify; content 7883 bytes |
| **T3** | D3-3 | `docs/research/DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md` | Planificado | mv sin renombre |
| **T3** | D3-4 | `docs/research/EXPERIMENT_01_PROBLEMS_QUERIES.md` | Planificado | mv |
| **T3** | D3-5 | `docs/evaluations/FASE_1_EXPERIMENTOS.md` (from ai-context) | Planificado | mv con renombre a evals category |
| **T4** Mover docs de evaluaciones, métricas y root research (8 archivos total: 6 E3 + 2 root research) | D4-1 | `docs/evaluations/EVALUATION_GUIDE.md` | Planificado | hash verify |
| **T4** | D4-2 | `docs/evaluations/EVALUATION_RESULTS_2026-12-04.md` (from EVALUATION_RESULTS) | Planificado | rename con fecha; hash verify |
| **T4** | D4-3 | `docs/analysis/METRICS_ANALYSIS_CONTEXT.md` (from ai-context/METRICS_ANALYSIS.md, 11784 bytes) | Planificado | rename con sufijo _CONTEXT; hash identical a memory version? si son byte-identicos, ambos tienen mismo hash |
| **T4** | D4-4 | `docs/analysis/METRICS_ANALYSIS_MEMORY.md` (from memory/METRICS_ANALYSIS.md, 11784 bytes) | Planificado | rename con sufijo _MEMORY; same as above |
| **T4** | D4-5 | `docs/analysis/METRICS_DISCARDED_COUNTING.md` (from memory/) | Planificado | mv desde memory/; nombre distintivo conservado |
| **T4** | D4-6 | `docs/analysis/VALIDATION_REPORT.md` (from memory) | Planificado | mv; nombre distintivo conservado |
| **T4** | D4-7 | `docs/analysis/AUDIT_STATUS_RESEARCH_RUN.md` (from research/) | Planificado | rename con sufijo _RESEARCH_RUN para diferenciar de workflow |
| **T4** | D4-8 | `docs/analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md` (from research/FINDINGS.root, size 5356 bytes) | Planificado | ya verificado diferente de WORKFLOW_FINDINGS; mv con nombre distintivo |
| **T5** Mover benchmarks AI (7 archivos + README) | D5-1 | `docs/benchmarks/README_MODEL_BENCHMARKS.md` (from ai-model-benchmark/README) | Planificado | rename + hash verify |
| **T5** | D5-2 | `docs/benchmarks/qwen35-9b/test-01-research-audit.md` | Planificado | mv preserving subdir; hash verify |
| **T5** | D5-3 | `docs/benchmarks/qwen35-9b/test-02-debugging.md` | Planificado | mv preserving subdir |
| **T5** | D5-4 | `docs/benchmarks/qwen35-9b/test-03-agent-handoff-design.md` | Planificado | mv preserving subdir |
| **T5** | D5-5 | `docs/benchmarks/qwen35-9b/test-04-technical-problem-solving.md` | Planificado | mv preserving subdir |
| **T5** | D5-6 | `docs/benchmarks/qwen4-35b/test-01-research-audit.md` | Planificado | mv preserving subdir |
| **T5** | D5-7 | `docs/benchmarks/qwen4-35b/test-01-research-audit-optimized.md` | Planificado | mv preserving subdir |
| **T6** Crear new indexes (3 archivos) | D6-1 | `docs/index.md` (nuevo) | Planificado | crear con navegación unificada |
| **T6** | D6-2 | `docs/research/INDEX.md` (nuevo) | Planificado | crear con enlaces internos; referencia a WORKER_FILTER_FIX en ruta actual |
| **T6** | D6-3 | `docs/evaluations/INDEX.md` (nuevo) | Planificado | crear con navegación interna |
| **T7** Actualizar referencias internas en docs movidos y root docs | D7-1 | `QWEN.md`, `AUDIT_FINDINGS.md`, `IMPLEMENTATION_PLAN.md` (refs a paths movidos) | Planificado | grep -r "docs/ai-context/", "memory/" → nuevas rutas; actualizar solo referencias, preservar contenido |
| **T7** | D7-2 | Actualizar refs en `docs/research/INDEX.md` (WORKER_FILTER_FIX ref a ruta actual `docs/ai-context/research/WORKER_FILTER_FIX.md`) | Planificado | lnk interno válido; verificar grep |
| **T7** | D7-3 | Verificar todos los .md movidos - refs internas a paths propios actualizados | Planificado | auto-check post-mv; cada doc con sus refs internas válidas |
| **T7** | D7-4 | Validación final: grep "docs/ai-context/", "memory/" → 0 ocurrencias no archivadas; verificar indexes existentes (INDEX.md, WORKER_FILTER_FIX) | Planificado | bash script validation; 0 links rotos excepto DOC_SYSTEM_REVIEW_2026-12-03.md:16 histórico conocido |

---

## Restricciones de Seguridad (verificar antes de cada movimiento)

1. **No eliminar**: Movimientos son transferencias relocacion (`os.rename` o `shutil.move`), no eliminación; el path fuente desaparece pero contenido se preserva. La restricción "no eliminar documentos" significa no pérdida de información, no literal mantener duplicados.
2. **No sobrescribir**: Si destino existe, detener y reportar (resuelto mediante sufijos distintivos ya definidos).
3. **No modificar código/tests/configuraciones**: SOLO .md files, NADA de `agent/*.py`, `backend/*`, `frontend/*`, configuraciones. Files outside docs/ permitidos para ref updates (QWEN.md, AUDIT_FINDINGS.md, IMPLEMENTATION_PLAN.md) - solo substitución de paths.
4. **Sin operaciones Git destructivas**: No `git reset`, `git clean`, `git checkout`, `git restore`, `git rebase`; ni staging o commits en esta ejecución.
5. **Conservar bytes por byte**: Hash SHA-256 pre y post debe ser idéntico para cada archivo transferido.

---

## Verificación Pre/Post

### Pre-movimiento
1. Calcular hash SHA-256 de archivo fuente
2. Validar extensión `.md`
3. Confirmar ruta existe y es legible
4. Registrar tamaño bytes (para colisiones confirmadas: 11784 para METRICS_ANALYSIS, 7883/5356 para FINDINGS variants)

### Post-movimiento
1. Verificar archivo existe en destino
2. Calcular hash SHA-256 destino
3. `hash_source == hash_destino` → ✓ válido
4. Validar referencias cruzadas actualizadas (grep en new indexes y archivos editados)
5. Confirmar `docs/index.md`, `docs/research/INDEX.md`, `docs/evaluations/INDEX.md` existen

---

## Criterios de Éxito

1. ✅ Directorios creados: 6 nuevos directoros en `docs/`
2. ✅ Archivos movidos: 3 (project) + 5 (research workflow+FASE) + 6 (E3 evaluaciones) + 2 (root research audit findings) + 7 (benchmarks) + 1 (session archivada) = **24 archivos** con hash verificado idéntico
3. ✅ Archivos conservados: archive/agent 26 files; agent component-coupled 2 files; searxng/trailsearch docs en su sitio; root docs 4 files; frontend README
4. ✅ Nuevos indexes creados: 3 nuevos INDEX.md + `docs/index.md` (total 4 archivos nuevos)
5. ✅ Referencias rotas históricas NO corregidas silenciosamente: `DOC_SYSTEM_REVIEW_2026-12-03.md` línea 16 mantiene target roto; documento archivado sin cambio de contenido histórico
6. ✅ WORKER_FILTER_FIX permanece en `docs/ai-context/research/WORKER_FILTER_FIX.md`; no movido; nuevos indexes referencian desde ruta actual
7. ✅ Sin código/modificaciones a componentes: SOLO .md files actualizados, NADA de `agent/*.py`, `backend/*`, `frontend/*`. Root docs (QWEN.md, AUDIT_FINDINGS.md, IMPLEMENTATION_PLAN.md) recibem solo ref updates.
8. ✅ Sin operaciones Git destructivas

---

## Riesgos y Contingencias

### Colisión de nombres incierta (`research/FINDINGS.md` raíz)

**Situación**: Dos archivos FINDINGS.md diferentes (7883 vs 5356 bytes); no se sabe si `research/FINDINGS.md.root` difiere suficientemente de `docs/ai-context/research/FINDINGS.md`.

**Acción antes de T4-D4-8**: Comparar contenido vía diff o hash. Si diferentes, mover con nombre `RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md`; si idéntico o incierto, dejar en memory y no mover.

**Stop condición**: No proceder al movimiento hasta confirmación de diferencia byte-per-byte.

### Referencia rota histórica (`DOC_SYSTEM_REVIEW_2026-12-03.md:16`)

**Situación**: Target `project/DOC_SYSTEM_INIT.md` no existe (documento histórico); no se debe fabricar ni corregir silenciosamente.

**Acción**: Mover documento a `docs/archive/sessions/`, mantener contenido original byte-per-byte, incluyendo referencia rota. Nuevos índices pueden documentar la referencia rota sin corregirla.

---

## Post-Reorganización: Informe Entregable

Al finalizar (si se ejecuta), generar informe que incluya:

1. **Movimientos completados**: checklist T1..T6 con S# y estado
2. **Verificaciones de hash**: tabla completa fuente/destino SHA-256 para cada archivo movido
3. **Problemas encontrados**: colisiones resueltas, conflictos, referencias rotas documentadas
4. **Tareas pendientes**: actualizaciones de referencias cruzadas restantes (no solo indexes), validación final de enlaces

---

## Notas Finales sobre Restricciones

- **README.md raíz**: preexistente usuario-modificado; NO editar bajo ninguna condición. Referencia a WORKER_FILTER_FIX puede permanecer como ruta legacy si fuera necesario documentar, pero mejor no tocar.
- **QWEN.md raíz**: permitido actualizar referencias a docs movidos (substitución de paths solo, preservar resto del contenido); verificar qué referencias necesita actualización antes de ejecutar cambios.

- **Referencias cruzadas obligatorias tras movimiento**:
  - `AUDIT_FINDINGS.md`: contiene refs obsoletas a `docs/ai-context/*`, `memory/*`; actualizar paths obligatoriamente para mantener enlaces válidos (autorizado por parent)
  - `IMPLEMENTATION_PLAN.md`: contiene refs obsoletas a `docs/ai-context/*`, `memory/*`; actualizar paths obligatoriamente para mantener enlaces válidos (autorizado por parent)
  - Estos documentos raíz permanecen en su ubicación original; solo se actualizan referencias internas, no se mueven ni borran
- **Decisiones pendientes sobre índices existentes**:
  - `docs/ai-context/INDEX.md`: índice que vincula todos los docs contextuales; DECISIÓN EXPLÍCITA requerida: (a) fusionar contenido en nuevo `docs/index.md` y eliminar archivo original, (b) mover a nueva ubicación con paths actualizados, o (c) mantener sin cambios si su función es cubierta por nuevos índices. No asumir sin autorización del parent.
  - `docs/archive/README.md`: nota índice para docs archivados; DECISIÓN EXPLÍCITA requerida: actualizar paths reflejando nueva estructura O dejar intacto. Incluir en allowed edit surfaces si se requiere actualización, de lo contrario preservar byte-for-byte.
- **No duplicación literal**: "no eliminar documentos" interpretado como no pérdida de información; move/rename es semánticamente distinto de delete, contenido preservado en nuevo path sin alteración.
- **DOC_SYSTEM_REVIEW_2026-12-03.md:16 histórico**: Referencia rota a `project/DOC_SYSTEM_INIT.md` que nunca existió; NO FABRICAR documento target. El archivo se archiva pero el link roto permanece como evidencio histórico.
- **Verificación de todos los links**: Task writer VERIFICA todos los links internos y path prose que se rompen por movimientos. Actualizaciones son SOLO substitución de paths obsoletos, NUNCA reescritura de contenido más allá de lo estrictamente necesario.

**Cuenta verificada de 24 archivos a mover**:
- P1: 3 archivos (project/arquitectura)
- R2: 5 archivos (research workflow + FASE_1_EXPERIMENTOS movido a evaluaciones)
- E3: 6 archivos (evaluaciones y métricas desde ai-context/ + memory/)
- Root research: 2 archivos (AUDIT_STATUS.md, FINDINGS.md desde raíz research/)
- Benchmarks: 7 archivos (README + qwen35-9b/4 files + qwen4-35b/2 files)
- Session archivada: 1 archivo (DOC_SYSTEM_REVIEW_2026-12-03.md)
- **Total**: 3+5+6+2+7+1 = **24 archivos** con hash SHA-256 verificado

**Índices nuevos a crear **(no cuentan como movimientos, son archivos adicionales)
- `docs/index.md`, `docs/research/INDEX.md`, `docs/evaluations/INDEX.md` (total 3 archivos nuevos de índices)

---

*Spec file corrected to observed state (verification completed Dec 10, 2026). Key changes:
1. Removed non-existent docs/ai-context/METRICS_DISCARDED_COUNTING.md claim; updated memory/ directory entry with correct files (FINDINGS, METRICS_ANALYSIS, METRICS_DISCARDED_COUNTING, VALIDATION_REPORT - 4 docs total)
2. Adjusted evaluation/metrics file count from 8 to 6 in Category E3; clarified root research files as SEPARATE category (not part of E3)
3. Clarified research/FINDINGS vs research/AUDIT_STATUS root files as DISTINCT (not uncertain collision); removed "Stop condición" requiring comparison before move
4. Total moved files corrected from 20 to **24** with verified arithmetic: P1(3)+R2(5)+E3(6)+RootResearch(2)+Benchmarks(7)+Session(1)=**24 archivos** con hash SHA-256 verificado
5. Updated task numbering: T1..T5 → **T1..T7**; added explicit T7 for reference updates after T6 indexes
6. REWRITTEN "Allowed Edit Surfaces" section: Now includes ALL exact SOURCE→DESTINATION path pairs for each of 24 file moves, plus all existing Markdown referrers requiring update (QWEN.md, AUDIT_FINDINGS.md, IMPLEMENTATION_PLAN.md, docs/ai-context/INDEX.md decision point, docs/archive/README.md user decision)
7. Updated security constraints: clarified SOLO .md files allowed for updates, NADA de código/agent/backend/frontend; root docs explicitly authorized for path substitution only
8. Added explicit decision points requiring parent authorization: (a) treatment of `docs/ai-context/INDEX.md` - merge/delete/move with updated paths, (b) treatment of `docs/archive/README.md` - update preserve byte-for-byte
9. Added explicit notes about DOC_SYSTEM_REVIEW_2026-12-03.md historic broken link; task writer VERIFICA todos los links internos y path prose; no fabricar documentos inexistentes
10. WORKER_FILTER_FIX permanece en `docs/ai-context/research/WORKER_FILTER_FIX.md`; no movido; nuevos indexes referencian desde ruta actual
Execution of actual moves delegated or runs in subsequent phase with hash verification and link checks.*
