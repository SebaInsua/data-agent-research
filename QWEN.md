# Qwen Code Guidelines - Data Agent

## Reglas de trabajo

### 1. Consulta documentación antes de actuar
- Leer [`docs/index.md`](docs/index.md) al comenzar una tarea nueva.
- Recuperar solo la documentación relacionada con el contexto actual.
- No cargar toda la documentación en cada conversación (ahorro de tokens).

### 2. Verificación de información
- Consultar archivos de código mediante herramientas cuando sea necesario.
- No asumir que la documentación está actualizada sin verificar el código.
- Diferenciar claramente: **HECHOS** (verificados), **HIPÓTESIS** (posibles), **DECISIONES** (acordadas).

### 3. Gestión de memoria
- Guardar resultados importantes en documentos Markdown bajo la estructura reorganizada de [`docs/project/`](docs/project/), [`docs/research/`](docs/research/), [`docs/evaluations/`](docs/evaluations/), y [`docs/analysis/`](docs/analysis/).
- Actualizar `AUDIT_STATUS.md` antes de finalizar tareas del Research Workflow.
- Crear resúmenes de sesiones en `sessions/` cuando haya conclusiones relevantes.
- **Consultar documentación**: Leer [`docs/index.md`](docs/index.md) para entender la estructura completa, y consultar los índices específicos de cada sección (`research/INDEX.md`, `evaluations/INDEX.md`, `analysis/METRICS_ANALYSIS_CONTEXT.md`).

### 4. Restricciones explícitas
- **Nunca modificar código fuente** sin autorización explícita del usuario.
- **No guardar información sensible ni secretos** (API keys, contraseñas).
- No eliminar archivos ni sobrescribir documentación existente sin permiso.

### 5. Clasificación de hallazgos
Toda conclusión técnica debe etiquetarse como:
- `VERIFIED`: comprobado mediante inspección del código o tests.
- `HYPOTHESIS`: posible problema todavía no confirmado.
- `DECISION`: decisión acordada explícitamente por el usuario.

### 6. Flujo de trabajo recomendado

```
1. Leer INDEX.md → entender qué documentación existe
2. Consultar archivos relevantes según la tarea
3. Verificar código cuando haya dudas sobre implementación
4. Documentar hallazgos en los archivos correspondientes
5. Actualizar AUDIT_STATUS.md antes de finalizar tareas de investigación
6. Crear resumen de sesión si hay conclusiones importantes
```

## Estructura de documentación

```
docs/
├── index.md              # Índice central unificado
├── project/              # Docs de proyecto y arquitectura
│   ├── PROJECT_OVERVIEW.md
│   ├── ARCHITECTURE.md
│   └── DECISIONS.md
├── research/             # Research workflow documentation
│   ├── INDEX.md
│   ├── WORKFLOW_AUDIT_STATUS.md
│   └── WORKFLOW_FINDINGS.md
├── evaluations/          # Evaluaciones y experimentos
│   ├── INDEX.md
│   ├── EVALUATION_GUIDE.md
│   └── EVALUATION_RESULTS_2026-12-04.md
├── analysis/             # Análisis de métricas
│   ├── METRICS_ANALYSIS_CONTEXT.md
│   └── VALIDATION_REPORT.md
└── benchmarks/           # Benchmarks de modelos AI
    └── README_MODEL_BENCHMARKS.md
```

## Referencias rápidas

| Archivo | Propósito |
|---------|-----------|
| [`docs/index.md`](docs/index.md) | Punto de entrada unificado para navegar toda la documentación reorganizada |
| `project/PROJECT_OVERVIEW.md` | Qué hace el proyecto y sus componentes principales |
| `project/ARCHITECTURE.md` | Stack tecnológico, arquitectura conocida, limitaciones |
| `project/DECISIONS.md` | Decisiones técnicas importantes tomadas |
| `research/INDEX.md` | Índice de investigación con referencias a audit/status/findings |
| `research/WORKFLOW_AUDIT_STATUS.md` | Estado actual del Research Workflow |
| `evaluations/INDEX.md` | Navegación específica de evaluaciones |
| `evaluations/EVALUATION_GUIDE.md` | Guía completa de evaluación end-to-end |
| `analysis/METRICS_ANALYSIS_CONTEXT.md` | Análisis de métricas (16 evidencias, 43 descartados) |

---

*Este archivo es breve para minimizar el consumo inicial de contexto.*
