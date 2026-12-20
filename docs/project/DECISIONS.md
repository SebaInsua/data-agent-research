# Decisiones Técnicas Acordadas - Data Agent v1

## Decisiones Confirmadas por el Usuario

### 1. No modificar código fuente sin autorización explícita
- **Decisión**: Qwen Code debe consultar la documentación (`docs/ai-context/`) antes de actuar y diferenciar claramente entre HECHOS (verificados), HIPÓTESIS (posibles) y DECISIONES (acordadas).
- **Evidencia**: Archivo `QWEN.md`, sección "Restricciones explícitas"
- **Estado**: ACTIVA

### 2. Clasificación de hallazgos con evidencia
- **Decisión**: Toda conclusión técnica debe etiquetarse explícitamente como:
  - `VERIFIED`: Comprobado mediante inspección del código o tests
  - `HYPOTHESIS`: Posible problema todavía no confirmado
  - `DECISION`: Decisión acordada explícitamente por el usuario
- **Evidencia**: Archivo `QWEN.md`, sección "Clasificación de hallazgos"
- **Estado**: ACTIVA

### 3. Consultar documentación antes de actuar
- **Decisión**: Qwen Code debe leer `docs/ai-context/INDEX.md` al comenzar una tarea nueva y recuperar solo la documentación relacionada con el contexto actual para ahorrar tokens.
- **Evidencia**: Archivo `QWEN.md`, sección "Reglas de trabajo"
- **Estado**: ACTIVA

### 4. Guardar resultados importantes en `docs/ai-context/`
- **Decisión**: Los hallazgos y conclusiones relevantes deben guardarse en los archivos correspondientes de `docs/ai-context/`, actualizando `AUDIT_STATUS.md` antes de finalizar tareas del Research Workflow.
- **Evidencia**: Archivo `QWEN.md`, sección "Gestión de memoria"
- **Estado**: ACTIVA

### 5. Crear resúmenes de sesiones cuando haya conclusiones relevantes
- **Decisión**: Cuando una sesión tenga conclusiones importantes, crear un resumen en el archivo correspondiente de `docs/ai-context/`.
- **Evidencia**: Archivo `QWEN.md`, sección "Gestión de memoria"
- **Estado**: ACTIVA

---

*Este archivo contiene exclusivamente decisiones técnicas explícitamente acordadas y confirmadas por el usuario. Las cuestiones pendientes de verificación (como la implementación de historial en PostgreSQL o el uso activo de Ollama) se documentan en `AUDIT_STATUS.md` o `FINDINGS.md` con su correspondiente estado de verificación.*
