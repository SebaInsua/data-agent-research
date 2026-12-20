# Índice Central Unificado — Data Agent v1

**Estado**: 2026-12-10 reorganización completa de documentación  
**Propósito**: Navegación unificada a toda la documentación reorganizada

---

## 📑 Estructura Documental

### 1. Proyecto y Arquitectura (`docs/project/`)

| Documento | Propósito |
|-----------|-----------|
| [PROJECT_OVERVIEW.md](project/PROJECT_OVERVIEW.md) | Objetivo, alcance y componentes del proyecto |
| [ARCHITECTURE.md](project/ARCHITECTURE.md) | Arquitectura técnica, stack tecnológico y limitaciones |
| [DECISIONS.md](project/DECISIONS.md) | Decisiones técnicas acordadas explícitamente |
| [RESEARCHFLOW_AI_ARCHITECTURE_PROPOSAL.md](project/RESEARCHFLOW_AI_ARCHITECTURE_PROPOSAL.md) | Propuesta arquitectónica de ResearchFlow AI — visión, responsabilidades por componente, artifact versionado, aprobación humana, implementación por etapas, decisiones pendientes |

---

### 2. Research Workflow (`docs/research/`)

| Documento | Propósito |
|-----------|-----------|
| [INDEX.md](research/INDEX.md) | Índice específico de research con navegación detallada |
| [WORKFLOW_AUDIT_STATUS.md](research/WORKFLOW_AUDIT_STATUS.md) | Estado actual de auditoría del Research Workflow |
| [WORKFLOW_FINDINGS.md](research/WORKFLOW_FINDINGS.md) | Hallazgos, problemas y áreas de mejora del workflow |
| [DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md](research/DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md) | Benchmark técnico de diagnóstico para investigación |
| [EXPERIMENT_01_PROBLEMS_QUERIES.md](research/EXPERIMENT_01_PROBLEMS_QUERIES.md) | Experimentos y problemas relacionados con queries |

**Nota**: `WORKER_FILTER_FIX.md` permanece en su ubicación actual: [`docs/ai-context/research/WORKER_FILTER_FIX.md`](./ai-context/research/WORKER_FILTER_FIX.md) — no se movió por restricciones de acoplamiento.

---

### 3. Evaluaciones (`docs/evaluations/`)

| Documento | Propósito |
|-----------|-----------|
| [INDEX.md](evaluations/INDEX.md) | Índice específico de evaluaciones |
| [FASE_1_EXPERIMENTOS.md](evaluations/FASE_1_EXPERIMENTOS.md) | Experimentos de umbral del worker y racional del evaluator |
| [EVALUATION_GUIDE.md](evaluations/EVALUATION_GUIDE.md) | Guía completa de evaluación end-to-end |
| [EVALUATION_RESULTS_2026-12-04.md](evaluations/EVALUATION_RESULTS_2026-12-04.md) | Resultados de evaluación del 4 dic 2026 (5 casos, métricas medidas) |

---

### 4. Análisis de Métricas (`docs/analysis/`)

| Documento | Propósito |
|-----------|-----------|
| [METRICS_ANALYSIS_CONTEXT.md](analysis/METRICS_ANALYSIS_CONTEXT.md) | Análisis de métricas del contexto (16 evidencias, 43 descartados) |
| [METRICS_ANALYSIS_MEMORY.md](analysis/METRICS_ANALYSIS_MEMORY.md) | Métricas históricas de memory (análisis complementario) |
| [METRICS_DISCARDED_COUNTING.md](analysis/METRICS_DISCARDED_COUNTING.md) | Conteo y análisis de métricas descartadas |
| [VALIDATION_REPORT.md](analysis/VALIDATION_REPORT.md) | Informe de validación de hallazgos |
| [AUDIT_STATUS_RESEARCH_RUN.md](analysis/AUDIT_STATUS_RESEARCH_RUN.md) | Estado de auditoría específico del research run (diferente de workflow) |
| [RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md](analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md) | Hallazgos diagnósticos del research run (5356 bytes, distinto de WORKFLOW_FINDINGS) |

---

### 5. Benchmarks de Modelos AI (`docs/benchmarks/`)

| Documento | Propósito |
|-----------|-----------|
| [README_MODEL_BENCHMARKS.md](benchmarks/README_MODEL_BENCHMARKS.md) | README central de benchmarks de modelos |
| **Qwen 3.5 (9B)** | |
| [`test-01-research-audit.md`](benchmarks/qwen35-9b/test-01-research-audit.md) | Auditoría de investigación |
| [`test-02-debugging.md`](benchmarks/qwen35-9b/test-02-debugging.md) | Capacidades de debugging |
| [`test-03-agent-handoff-design.md`](benchmarks/qwen35-9b/test-03-agent-handoff-design.md) | Diseño de handoff de agente |
| [`test-04-technical-problem-solving.md`](benchmarks/qwen35-9b/test-04-technical-problem-solving.md) | Resolución técnica de problemas |
| **Qwen 4 (35B)** | |
| [`test-01-research-audit.md`](benchmarks/qwen4-35b/test-01-research-audit.md) | Auditoría de investigación (versión base) |
| [`test-01-research-audit-optimized.md`](benchmarks/qwen4-35b/test-01-research-audit-optimized.md) | Auditoría optimizada |

---

### 6. Archivo Histórico (`docs/archive/`)

- **[README.md](archive/README.md)**: Índice de documentación archivada
- **Sesiones**: [`DOC_SYSTEM_REVIEW_2026-12-03.md`](archive/sessions/DOC_SYSTEM_REVIEW_2026-12-03.md) — revisión histórica con referencia rota preservada (línea 16)

---

## 🧭 Flujo de Consulta Recomendado

1. **Inicio**: Lee `INDEX.md` para entender la estructura completa
2. **Contexto general**: Revisa `project/PROJECT_OVERVIEW.md`
3. **Arquitectura**: Consulta `project/ARCHITECTURE.md` para stack y limitaciones
4. **Estado actual**: Revisa `research/WORKFLOW_AUDIT_STATUS.md` antes de comenzar trabajo
5. **Problemas activos**: Consulta `research/WORKFLOW_FINDINGS.md` para áreas de atención
6. **Evaluaciones**: Para análisis detallado, consulta `evaluations/EVALUATION_GUIDE.md`

---

## 📋 Referencias Externas a Documentación No Movida

| Documento | Ruta Actual | Notas |
|-----------|-------------|-------|
| `WORKER_FILTER_FIX.md` | [`docs/ai-context/research/WORKER_FILTER_FIX.md`](./ai-context/research/WORKER_FILTER_FIX.md) | No movido por restricciones de acoplamiento funcional |

---

## Notas sobre índices existentes

- **docs/ai-context/INDEX.md** - Este archivo histórico se conserva intacto como registro del estado anterior a la reorganización. Contiene referencias a rutas antiguas que pueden no ser válidas actualmente.
- **docs/archive/README.md** - Permanece byte-for-byte sin cambios como documentación archivada histórica.

---

*Esta documentación archivada está disponible solo con fines históricos. Para navegación actualizada, consulta [docs/index.md](index.md) que contiene la estructura completa reorganizada.*
