# Índice de Investigación — Research Workflow Documentation

**Propósito**: Navegación detallada a toda la documentación del Research Workflow  
**Fecha**: 2026-12-10 (post-reorganización)

---

## 📑 Archivos Principales

### Estado y Auditoría

| Documento | Propósito | Ruta |
|-----------|-----------|------|
| [WORKFLOW_AUDIT_STATUS.md](WORKFLOW_AUDIT_STATUS.md) | Estado actual de auditoría del Research Workflow | research/WORKFLOW_AUDIT_STATUS.md (ex: ai-context/research/AUDIT_STATUS.md) |
| [AUDIT_STATUS_RESEARCH_RUN.md](../analysis/AUDIT_STATUS_RESEARCH_RUN.md) | Estado específico del research run (análisis separado) | analysis/AUDIT_STATUS_RESEARCH_RUN.md (ex: research/AUDIT_STATUS.md) |

### Hallazgos y Problemas

| Documento | Propósito | Ruta |
|-----------|-----------|------|
| [WORKFLOW_FINDINGS.md](WORKFLOW_FINDINGS.md) | Hallazgos, problemas y áreas de mejora del workflow | research/WORKFLOW_FINDINGS.md (ex: ai-context/research/FINDINGS.md, 7883 bytes) |
| [RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md](../analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md) | Hallazgos diagnósticos del research run | analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md (ex: research/FINDINGS.md, 5356 bytes, DIFERENTE de WORKFLOW_FINDINGS) |

---

## 🔬 Documentación Técnica

### Benchmarks y Diagnóstico

| Documento | Propósito | Ruta |
|-----------|-----------|------|
| [DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md](DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md) | Benchmark técnico de diagnóstico para investigación | research/DIAGNOSTIC_BENCHMARK_02_TECHNICAL_RESEARCH_WORKFLOW.md |
| [EXPERIMENT_01_PROBLEMS_QUERIES.md](EXPERIMENT_01_PROBLEMS_QUERIES.md) | Experimentos y problemas relacionados con queries | research/EXPERIMENT_01_PROBLEMS_QUERIES.md |

### Correcciones Implementadas

**Nota importante sobre `WORKER_FILTER_FIX.md`**:
- Este documento **permanece en su ubicación original** por restricciones de acoplamiento funcional
- Ruta actual: [`docs/ai-context/research/WORKER_FILTER_FIX.md`](../ai-context/research/WORKER_FILTER_FIX.md)
- Contenido: Corrección del filtrado excesivo del worker (umbral 75 chars), mejora de queries del planner, rationale del evaluator

---

## 📊 Métricas y Análisis

Ver también en **`docs/analysis/`**:

| Archivo | Propósito | Ruta |
|---------|-----------|------|
| [METRICS_ANALYSIS_CONTEXT.md](../analysis/METRICS_ANALYSIS_CONTEXT.md) | Análisis de métricas del contexto (16 evidencias, 43 descartados) | analysis/METRICS_ANALYSIS_CONTEXT.md (ex: ai-context/METRICS_ANALYSIS.md, 11784 bytes) |
| [METRICS_ANALYSIS_MEMORY.md](../analysis/METRICS_ANALYSIS_MEMORY.md) | Métricas históricas de memory (análisis complementario) | analysis/METRICS_ANALYSIS_MEMORY.md (ex: memory/METRICS_ANALYSIS.md, 11784 bytes, **identico** a versión anterior) |
| [METRICS_DISCARDED_COUNTING.md](../analysis/METRICS_DISCARDED_COUNTING.md) | Conteo y análisis de métricas descartadas | analysis/METRICS_DISCARDED_COUNTING.md (ex: memory/METRICS_DISCARDED_COUNTING.md, 12245 bytes → renumerado) |
| [VALIDATION_REPORT.md](../analysis/VALIDATION_REPORT.md) | Informe de validación de hallazgos | analysis/VALIDATION_REPORT.md (ex: memory/VALIDATION_REPORT.md, 11827 bytes) |

---

## 🔗 Referencias a Otras Secciones

- **Proyecto y Arquitectura**: [`docs/project/`](../project/)
  - [PROJECT_OVERVIEW.md](../project/PROJECT_OVERVIEW.md)
  - [ARCHITECTURE.md](../project/ARCHITECTURE.md)
  - [DECISIONS.md](../project/DECISIONS.md)

- **Evaluaciones**: [`docs/evaluations/`](../evaluations/)
  - [INDEX.md](../evaluations/INDEX.md) — Índice específico de evaluaciones
  - [FASE_1_EXPERIMENTOS.md](../evaluations/FASE_1_EXPERIMENTOS.md)
  - [EVALUATION_GUIDE.md](../evaluations/EVALUATION_GUIDE.md)
  - [EVALUATION_RESULTS_2026-12-04.md](../evaluations/EVALUATION_RESULTS_2026-12-04.md)

---

## 📝 Historial de Cambios

### Renombres para Evitar Colisiones

| Nombre Anterior | Nuevo Nombre | Razón |
|-----------------|--------------|-------|
| `ai-context/research/AUDIT_STATUS.md` | [WORKFLOW_AUDIT_STATUS.md](WORKFLOW_AUDIT_STATUS.md) | Distintivo de workflow audit status |
| `ai-context/research/FINDINGS.md` | [WORKFLOW_FINDINGS.md](WORKFLOW_FINDINGS.md) | 7883 bytes, diferente de root research FINDINGS |
| `research/AUDIT_STATUS.md` | [AUDIT_STATUS_RESEARCH_RUN.md](../analysis/AUDIT_STATUS_RESEARCH_RUN.md) | Sufijo _RESEARCH_RUN para diferenciar |
| `research/FINDINGS.md` | [RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md](../analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md) | 5356 bytes, diferente de WORKFLOW_FINDINGS (7883 bytes) |

### Documentación No Movida

- `docs/ai-context/research/WORKER_FILTER_FIX.md` — **permanece en ubicación actual** por restricciones de acoplamiento funcional
- [`docs/archive/`](../archive/) — 26 archivos históricos en archive/agent/* (sin cambios)

---

*Este índice proporciona navegación completa a toda la documentación del Research Workflow, incluyendo referencias cruzadas a las secciones analizíticas y de evaluación.*
