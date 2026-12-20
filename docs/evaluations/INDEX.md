# Índice de Evaluaciones — Documentation on System Evaluation

**Propósito**: Navegación detallada a toda la documentación de evaluaciones y experimentos  
**Fecha**: 2026-12-10 (post-reorganización)

---

## 📑 Archivos Principales

### Resultados de Evaluación

| Documento | Propósito | Ruta |
|-----------|-----------|------|
| [EVALUATION_GUIDE.md](EVALUATION_GUIDE.md) | Guía completa de evaluación end-to-end con metodología y criterios | evaluations/EVALUATION_GUIDE.md (ex: ai-context/EVALUATION_GUIDE.md, 14703 bytes) |
| [EVALUATION_RESULTS_2026-12-04.md](EVALUATION_RESULTS_2026-12-04.md) | Resultados completos de evaluación end-to-end (5 casos de prueba, métricas medidas) | evaluations/EVALUATION_RESULTS_2026-12-04.md (ex: ai-context/EVALUATION_RESULTS.md, fecha agregada al nombre) |

### Experimentos y Análisis

| Documento | Propósito | Ruta |
|-----------|-----------|------|
| [FASE_1_EXPERIMENTOS.md](FASE_1_EXPERIMENTOS.md) | Experimentos de umbral del worker (5 umbrales × 4 proveedores) + historial del rationale del evaluator | evaluations/FASE_1_EXPERIMENTOS.md (ex: ai-context/FASE_1_EXPERIMENTOS.md, 10200 bytes) |

---

## 📊 Referencias Cruzadas a Análisis de Métricas

Ver también en **`docs/analysis/`**:

| Archivo | Propósito | Ruta |
|---------|-----------|------|
| [METRICS_ANALYSIS_CONTEXT.md](../analysis/METRICS_ANALYSIS_CONTEXT.md) | Análisis de métricas del contexto (16 evidencias aceptadas en audit-20261204171736, 43 descartados, determinación de falsos descartes) | analysis/METRICS_ANALYSIS_CONTEXT.md (ex: ai-context/METRICS_ANALYSIS.md) |
| [METRICS_ANALYSIS_MEMORY.md](../analysis/METRICS_ANALYSIS_MEMORY.md) | Métricas históricas de memory (análisis complementario) | analysis/METRICS_ANALYSIS_MEMORY.md (ex: memory/METRICS_ANALYSIS.md, 11784 bytes, **byte-identico** a versión ai-context) |
| [METRICS_DISCARDED_COUNTING.md](../analysis/METRICS_DISCARDED_COUNTING.md) | Conteo y análisis de métricas descartadas | analysis/METRICS_DISCARDED_COUNTING.md (ex: memory/METRICS_DISCARDED_COUNTING.md, 12245 bytes → renomerado) |
| [VALIDATION_REPORT.md](../analysis/VALIDATION_REPORT.md) | Informe de validación de hallazgos | analysis/VALIDATION_REPORT.md (ex: memory/VALIDATION_REPORT.md, 11827 bytes) |

### Análisis Específicos del Research Run

| Archivo | Propósito | Ruta |
|---------|-----------|------|
| [AUDIT_STATUS_RESEARCH_RUN.md](../analysis/AUDIT_STATUS_RESEARCH_RUN.md) | Estado de auditoría específico del research run (DIFERENTE de WORKFLOW_AUDIT_STATUS) | analysis/AUDIT_STATUS_RESEARCH_RUN.md (ex: research/AUDIT_STATUS.md, 4581 bytes, renomerado con _RESEARCH_RUN) |
| [RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md](../analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md) | Hallazgos diagnósticos del research run (DIFERENTE de WORKFLOW_FINDINGS workflow audit) | analysis/RESEARCH_RUN_DIAGNOSTIC_FINDINGS.md (ex: research/FINDINGS.md, 5356 bytes, renomerado) |

---

## 📋 Relación con Otras Secciones Documentales

- **Research Workflow**: [`docs/research/`](../research/)
  - [INDEX.md](../research/INDEX.md) — Índice específico de research
  - [WORKFLOW_AUDIT_STATUS.md](../research/WORKFLOW_AUDIT_STATUS.md)
  - [WORKFLOW_FINDINGS.md](../research/WORKFLOW_FINDINGS.md) (7883 bytes, DIFERENTE de RESEARCH_RUN_DIAGNOSTIC_FINDINGS que es 5356 bytes)

- **Proyecto y Arquitectura**: [`docs/project/`](../project/)
  - [PROJECT_OVERVIEW.md](../project/PROJECT_OVERVIEW.md)
  - [ARCHITECTURE.md](../project/ARCHITECTURE.md)
  - [DECISIONS.md](../project/DECISIONS.md)

- **Índice Central Unificado**: [`docs/index.md`](../index.md) — Navegación completa

---

## 📝 Historial de Renombres y Colisiones Resueltas

| Archivo Original | Nuevo Nombre | Notas sobre Colisiones |
|------------------|--------------|----------------------|
| `ai-context/EVALUATION_GUIDE.md` | [EVALUATION_GUIDE.md](EVALUATION_GUIDE.md) | Sin colisión, movido sin renombre |
| `ai-context/EVALUATION_RESULTS.md` | [EVALUATION_RESULTS_2026-12-04.md](EVALUATION_RESULTS_2026-12-04.md) | Fecha agregada para distintividad |
| `ai-context/FASE_1_EXPERIMENTOS.md` | [FASE_1_EXPERIMENTOS.md](FASE_1_EXPERIMENTOS.md) | Moved a evaluaciones (experiments como evaluación) |

---

## 🔍 Guía de Uso

### Para Evaluación End-to-End
1. Comienza con [`EVALUATION_GUIDE.md`](EVALUATION_GUIDE.md) para metodología completa
2. Consulta [`EVALUATION_RESULTS_2026-12-04.md`](EVALUATION_RESULTS_2026-12-04.md) para resultados del 4 dic 2026:
   - 5 casos de prueba con métricas medidas
   - Hechos comprobados vs hipótesis
   - Línea base para priorizar mejoras

### Para Análisis Detallado de Métricas
- [`METRICS_ANALYSIS_CONTEXT.md`](../analysis/METRICS_ANALYSIS_CONTEXT.md): Análisis de las 16 evidencias aceptadas en audit-20261204171736, evaluación de los 43 descartados, determinación de falsos descartes

### Para Experimentos de Umbral
- [`FASE_1_EXPERIMENTOS.md`](FASE_1_EXPERIMENTOS.md): 
  - 5 umbrales × 4 proveedores (experimentación completa)
  - Historial del rationale del evaluator ("no ventas" → lógica `has_sales_data`)

---

*Este índice proporciona navegación completa a toda la documentación de evaluaciones, con referencias cruzadas al análisis de métricas y al Research Workflow.*
