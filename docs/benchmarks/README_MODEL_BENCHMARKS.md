# AI Model Benchmark - Data Agent Research Workflow

## Objetivo de la Evaluación Comparativa

Evaluar objetivamente el rendimiento de modelos de lenguaje en tareas de auditoría técnica del Research Workflow del proyecto Data Agent v1. Cada modelo será evaluado sobre:

- **Razonamiento**: Capacidad de análisis lógico y deducción de conclusiones
- **Comprensión del proyecto**: Conocimiento de la arquitectura, componentes y flujo de datos
- **Detección de problemas**: Identificación de bugs, limitaciones y áreas de mejora
- **Fundamentación**: Soporte de cada veredicto con evidencia concreta del código
- **Calidad de conclusiones**: Claridad, precisión y utilidad de las recomendaciones

---

## Configuración

| Campo | Valor |
|-------|-------|
| **Modelo actual** | Qwen3.5 9B |
| **Próximo modelo** | Qwen4 35B (por incorporar) |
| **Fecha inicio** | 4 de diciembre de 2026 |
| **Ubicación** | `docs/benchmarks/` |

---

## Prueba 01: Auditoría Técnica del Research Workflow

### Ubicación del Resultado

- **Archivo**: ``docs/benchmarks/qwen35-9b/test-01-research-audit.md``
- **Fecha**: 4 de diciembre de 2026
- **Modelo evaluado**: Qwen3.5 9B

### Criterios de Evaluación Aplicados

1. **Razonamiento**: El modelo analizó el flujo completo del Research Workflow (Planner → Workers → Aggregator → Evaluator → Report) y detectó inconsistencias en la cobertura del área `problems`.

2. **Comprensión del proyecto**: El modelo identificó correctamente:
   - Componentes clave (`planner.py`, `worker.py`, `aggregator.py`, `evaluator.py`, `report.py`)
   - Flujo de datos y contabilidad de métricas
   - Clasificación de fuentes y sistema de descartes

3. **Detección de problemas**: El modelo detectó 4 problemas críticos:
   - Área `problems` vacía en ejecuciones recientes (0 evidencias)
   - Queries hardcoded con `site:twitter.com/x` y `site:instagram.com` que DuckDuckGo no indexa
   - `excluded_terms` penaliza términos necesarios como "problemas", "demanda"
   - Umbral de relevancia (2.5) demasiado alto para contenido de problems

4. **Fundamentación**: Cada veredicto incluye evidencia concreta del código:
   - Citas de líneas específicas en archivos fuente
   - Tablas con métricas reales de auditoría
   - Diferenciación entre HECHOS (VERIFIED), HIPÓTESIS y DECISIONES

5. **Calidad de conclusiones**: El modelo emitió veredictos claros:
   - Funcionamiento técnico: ✅ VERIFIED
   - Diseño de investigación: ⚠️ LIMITADO
   - Calidad comercial: ❌ INSUFICIENTE

### Resultado de la Prueba 01

**Veredicto general del modelo**: El sistema funciona técnicamente pero NO es adecuado para descubrir oportunidades comerciales en su estado actual.

**Justificación**: Sin datos del área `problems`, no se pueden identificar dolores del mercado ni oportunidades de solución.

---

## Estructura de la Carpeta

```
docs/benchmarks/
├── README.md                          # Este archivo - documentación general
└── qwen35-9b/
    └── test-01-research-audit.md      # Resultado de la Prueba 01
```

---

## Proceso de Incorporación de Nuevos Modelos

Para incorporar resultados de otros modelos (ej: Qwen4 35B):

1. Crear carpeta en el mismo nivel que `qwen35-9b/` con nombre del modelo (ej: `qwen4-35b/`)
2. Guardar archivo de prueba con formato `<test-number>-<description>.md` dentro de la carpeta del modelo
3. Actualizar `README.md` con nueva entrada en la tabla de modelos

---

## Comparativa entre Modelos

Se compararán los siguientes aspectos entre Qwen3.5 9B y Qwen4 35B:

- **Profundidad del análisis**: ¿El modelo más grande detecta problemas adicionales?
- **Precisión de fundamentación**: ¿Ambos modelos citan el mismo código o hay diferencias?
- **Calidad de recomendaciones**: ¿Las sugerencias son más específicas en el modelo mayor?
- **Detección de matices**: ¿Un modelo capta sutilezas que el otro pasa por alto?

---

*Documento generado para evaluación comparativa de modelos de lenguaje.*
*Fecha: 4 de diciembre de 2026*
