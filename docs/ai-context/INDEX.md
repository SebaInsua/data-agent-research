# Índice de Documentación - Data Agent v1

## Navegación por Tarea

### ¿Qué hace el proyecto?
- Lee: [PROJECT_OVERVIEW.md](../project/PROJECT_OVERVIEW.md)

### ¿Cómo está estructurada la arquitectura técnica?
- Lee: [ARCHITECTURE.md](../project/ARCHITECTURE.md)
  - Stack tecnológico verificado
  - Componentes del Research Workflow
  - Limitaciones conocidas (clasificadas)

### ¿Qué decisiones técnicas se han acordado?
- Lee: [DECISIONS.md](../project/DECISIONS.md)
  - Decisiones explícitamente confirmadas por el usuario

### ¿Cuál es el estado actual del Research Workflow?
- Lee: [WORKFLOW_AUDIT_STATUS.md](../research/WORKFLOW_AUDIT_STATUS.md)
  - Hallazgos de auditoría del workflow
  - Cuestiones pendientes de verificación

### ¿Qué problemas o dudas requieren atención?
- Lee: [WORKFLOW_FINDINGS.md](../research/WORKFLOW_FINDINGS.md)
  - Problemas conocidos
  - Áreas de mejora

### ¿Cuál es la calidad real de una investigación específica?
- Lee: [METRICS_ANALYSIS_CONTEXT.md](../analysis/METRICS_ANALYSIS_CONTEXT.md)
  - Análisis de las 16 evidencias aceptadas en audit-20261204171736
  - Evaluación de los 43 descartados y determinación de falsos descartes
  - Diagnóstico del área problems que no produjo evidencias
  - Identificación de problemas en Planner o Worker
  - Determinación de valor comercial de la investigación
  - Recomendaciones para evaluar (no decisiones implementadas)

### ¿Cuáles son las mejoras recientes implementadas?
- Lee: [WORKER_FILTER_FIX.md](research/WORKER_FILTER_FIX.md)
  - Corrección del filtrado excesivo del worker (umbral 75 chars)
  - Mejora de queries del planner (sin site: restrictions en Twitter/Instagram)
  - Rationale del evaluator con has_sales_data

---

## Estructura de Carpetas

```
docs/ai-context/
├── INDEX.md              # Este archivo: índice y navegación
├── PROJECT_OVERVIEW.md   # Objetivo, alcance, componentes
├── ARCHITECTURE.md       # Arquitectura técnica y limitaciones
├── DECISIONS.md          # Decisiones técnicas acordadas
├── EVALUATION_RESULTS.md # Resultados de evaluación end-to-end (4 dic 2026)
└── research/
    ├── AUDIT_STATUS.md   # Estado de auditoría del Research Workflow
    └── FINDINGS.md       # Hallazgos, problemas, dudas pendientes
```

## Documentación de Evaluación

- **EVALUATION_RESULTS.md**: Resultados completos de la evaluación end-to-end con 5 casos de prueba, métricas medidas, hechos comprobados vs hipótesis, y línea de base para priorizar mejoras (4 dic 2026)

---

## Flujo de Consulta Recomendado

1. **Inicio**: Lee `INDEX.md` para entender la estructura
2. **Contexto general**: Revisa `PROJECT_OVERVIEW.md`
3. **Arquitectura**: Consulta `ARCHITECTURE.md` para conocer el stack y limitaciones
4. **Estado actual**: Revisa `WORKFLOW_AUDIT_STATUS.md` antes de comenzar trabajo
5. **Problemas activos**: Consulta `WORKFLOW_FINDINGS.md` para áreas de atención

---

*Esta documentación es persistente y debe consultarse antes de realizar modificaciones al proyecto.*
