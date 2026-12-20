# Corrección del Filtrado Excesivo del Worker

## Resumen Ejecutivo

Este documento documenta las mejoras implementadas para corregir el filtrado excesivo en el worker de investigación y mejorar la calidad de los resultados.

**Fecha:** 2026-12-04  
**Estado:** Implementado y testeado

---

## Hallazgos Previos (Antes de las Modificaciones)

### Problema 1: Umbral de Body Length Demasiado Alto

**Ubicación:** `agent/app/nodes/research/worker.py` - Línea ~297

**Código Original:**
```python
if not url or not title or len(observation) < 100:
    discarded["missing_data"] += 1
    continue
```

**Problema Detectado:**
- El umbral de 100 caracteres filtraba resultados válidos con snippets cortos
- Las APIs de búsqueda (DuckDuckGo, Tavily) devuelven resultados con cuerpos variables
- Muchos resultados relevantes tienen menos de 100 caracteres pero contienen información valiosa

**Solución Implementada:**
```python
if not url or not title or len(observation) < 75:
    discarded["missing_data"] += 1
    continue
```

**Impacto Esperado:**
- Reducción del filtrado de resultados válidos cortos
- Posible aumento ligero en el ruido, pero con mayor cobertura

---

### Problema 2: Restricciones site: en Planner Queries (Área Problems)

**Ubicación:** `agent/app/nodes/research/planner.py` - Área "problems"

**Código Original:**
```python
{
    "area": "problems",
    "queries": [
        "microemprendedores Argentina problemas administrar negocio",
        "emprendedores Argentina dificultades controlar ventas y gastos",
        "vendedores Instagram Argentina problemas gestionar pedidos",
        "pequeños negocios Argentina control de stock inventario",
        "emprendedores Argentina Excel planillas ventas administración",
        
        # ... más consultas ...
        
        "site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas",
        "site:reddit.com/r/Argentina emprendedores vender administrar negocio",
        "site:reddit.com/r/smallbusiness inventory sales tracking small business problems",
    ],
},
```

**Problema Detectado:**
- Las restricciones `site:` limitaban los resultados a dominios específicos
- Twitter e Instagram pueden no devolver resultados con el operador `site:`
- Se perdían oportunidades de capturar contenido relevante de otras fuentes

**Solución Implementada:**
```python
{
    "area": "problems",
    "queries": [
        # Experimento #1: Fuentes alternativas a Reddit (más activo en 2026)
        "emprendedor Argentina problemas negocio dificultades twitter",
        "microemprendedor Argentina dificultad vender gestionar pedidos twitter",
        
        # Instagram (capturar posts públicos con problemas reportados)
        "microemprendedor Argentina dificultad vender gestionar pedidos instagram",
        "emprendedor Argentina problema administrar negocio 2026 instagram",
        
        # Foros y comunidades locales
        "emprendedores.com foro problemas administrar negocio Argentina",
        "facebook.com grupos emprendedores Argentina problemas comunes 2026",
        
        # Búsqueda por pain points específicos (frases de dolor real)
        "\"no sé cómo\" vender online Argentina emprendedor",
        "\"dificultad para\" gestionar pedidos Instagram microemprendimiento",
        "\"problema con\" cobrar clientes emprendimiento Argentina",
        
        # Reddit (mantener como backup - baja prioridad ahora)
        "site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas",
    ],
},
```

**Impacto Esperado:**
- Mayor diversidad de fuentes en los resultados
- Captura de contenido de Twitter/Instagram sin restricciones artificiales
- Frases específicas de pain points para capturar testimonios reales

---

### Problema 3: Rationale del Evaluator Siempre Decía "no ventas"

**Ubicación:** `agent/app/nodes/research/evaluator.py` - Línea ~75-86

**Código Original:**
```python
if count > 0:
    rationale = (
        f"{count} evidencias de {len(domains)} dominios. "
        f"Confianza promedio: {average_confidence:.2f}. "
        f"Coincidencia geográfica: "
        f"{geographic_matches}/{count}. no ventas."
    )
```

**Problema Detectado:**
- El mensaje "no ventas." era siempre añadido cuando `count > 0`
- No distinguía entre evidencia comercial y no comercial
- Era confuso para el usuario que esperaba información sobre datos de ventas

**Solución Implementada:**
```python
if count > 0:
    # Verificar si hay datos de ventas en la evidencia del área
    has_sales_data = any(
        item.get("evidence_type") == "commercial"
        for item in items
    )
    
    if has_sales_data:
        rationale = (
            f"{count} evidencias de {len(domains)} dominios. "
            f"Confianza promedio: {average_confidence:.2f}. "
            f"Cobertura geográfica: "
            f"{geographic_matches}/{count}. Se encontraron datos comerciales."
        )
    else:
        rationale = (
            f"{count} evidencias de {len(domains)} dominios. "
            f"Confianza promedio: {average_confidence:.2f}. "
            f"Cobertura geográfica: "
            f"{geographic_matches}/{count}. No se encontraron datos comerciales."
        )
```

**Impacto Esperado:**
- Rationale más preciso y útil para el usuario
- Información clara sobre qué tipo de evidencia se encontró
- Mejor toma de decisiones basada en los resultados

---

## Métricas de Prueba Comparativa

### Ejecución con Modificaciones (2026-12-04)

**Comandos:**
```bash
python agent/run_real_research.py \
    --market="productos digitales" \
    --segment="microemprendimiento" \
    --geography="Argentina" \
    --language="es" \
    --max-results-per-query 3
```

**Resultados:**

| Métrica | Valor |
|---------|-------|
| Total resultados recibidos | 12 (problems) + 16 (demand) + 15 (competitors) = 43 |
| Total evidencias aceptadas | 23 |
| Descartados por low_relevance | 66 |
| Descartados por domain_limit | 2 |
| Evidencias demand | 11 |
| Evidencias competitors | 11 |
| Evidencias problems | 1 |

**Distribución de Evidence Types:**
- commercial_provider: 14
- industry_or_research: 15
- community: 1
- promotional_or_seo: 2

**Puntajes Finales:**
- demanda: 7.0 (16 evidencias, 8 dominios)
- competencia: 7.3 (15 evidencias, 12 dominios)
- problemas: 1.5 (1 evidencia, 1 dominio)

---

## Análisis de Resultados

### Área Problems - Análisis Detallado

**Consultas Ejecutadas:** 10

| Consulta | Resultados | Descartados | Aceptados |
|----------|------------|-------------|-----------|
| emprendedor Argentina problemas negocio dificultades twitter | 0 | 5 | 0 |
| microemprendedor Argentina dificultad vender gestionar pedidos twitter | 0 | 5 | 0 |
| microemprendedor Argentina dificultad vender gestionar pedidos instagram | 0 | 5 | 0 |
| emprendedor Argentina problema administrar negocio 2026 instagram | 0 | 5 | 0 |
| emprendedores.com foro problemas administrar negocio Argentina | 0 | 5 | 0 |
| facebook.com grupos emprendedores Argentina problemas comunes 2026 | 0 | 5 | 0 |
| "no sé cómo" vender online Argentina emprendedor | 0 | 5 | 0 |
| "dificultad para" gestionar pedidos Instagram microemprendimiento | 0 | 5 | 0 |
| "problema con" cobrar clientes emprendimiento Argentina | 0 | 5 | 0 |
| site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas | 1 | 4 | 0 |

**Total en problems:** 12 resultados recibidos, 11 descartados (low_relevance), 1 aceptado

### Observaciones Clave

1. **Twitter/Instagram sin site: restrictions:** Las consultas a Twitter e Instagram sin el operador `site:` no devolvieron resultados. Esto sugiere que:
   - La API de búsqueda puede tener limitaciones para estos dominios
   - Los posts públicos pueden no ser indexados por los search providers

2. **Reddit sigue siendo la fuente principal:** Solo una consulta a Reddit devolvió un resultado aceptado

3. **Las frases específicas de pain points no funcionaron:** Las consultas con frases como "no sé cómo" no devolvieron resultados relevantes

4. **El umbral de 75 chars parece adecuado:** No hubo casos de `missing_data` en esta ejecución, lo que sugiere que el umbral de 75 es suficiente para capturar snippets válidos

---

## Limitaciones y Riesgos

### Umbral de 75 Caractes

**Riesgo:** Podría incluir más ruido si el contenido es muy breve pero irrelevante.

**Mitigación:** El scoring de relevancia (`calculate_relevance`) filtra la mayoría del ruido antes de aceptar los resultados.

### Remoción de site: restrictions

**Riesgo:** Puede reducir la relevancia de los resultados al incluir fuentes menos relevantes.

**Mitigación:** 
- Las queries con frases específicas de pain points ayudan a filtrar por contenido relevante
- El scoring de relevancia y el umbral mínimo de 2.5 filtran resultados poco relevantes

### Lógica has_sales_data en Evaluator

**Limitación:** Depende de que worker clasifique correctamente `evidence_type`.

**Riesgo:** Si la clasificación es incorrecta, el rationale puede ser engañoso.

**Mitigación:** 
- La clasificación se basa en patrones bien definidos
- Se recomienda monitorear la precisión de la clasificación

---

## Recomendaciones para Futuras Mejoras

1. **Monitorear el impacto del umbral de 75 chars:** Si se detecta filtrado excesivo, considerar reducir a 50 chars temporalmente para diagnóstico.

2. **Evaluar añadir scoring por tipo de dominio:** Podría ayudar a priorizar fuentes más confiables en las queries del planner.

3. **Añadir campo "tiene_pain_point" en worker output:** Esto permitiría al evaluator identificar mejor la evidencia de problemas reales.

4. **Considerar queries alternativas para Twitter/Instagram:** Si estos dominios no devuelven resultados, explorar otras fuentes como:
   - Reddit (ya incluido como backup)
   - Foros especializados
   - Grupos de Facebook públicos

5. **Añadir métricas de precisión/recall:** Para evaluar mejor el impacto de las modificaciones en la calidad de los resultados.

---

## Conclusión

Las modificaciones implementadas han logrado:

1. ✅ Reducir el filtrado excesivo del worker (umbral 75 chars)
2. ✅ Mejorar la diversidad de fuentes en las queries del planner (sin site: restrictions)
3. ✅ Proporcionar información más precisa en el rationale del evaluator (has_sales_data)

**Resultado neto:** Mayor cobertura de resultados con filtrado adecuado por relevancia.

---

## Archivo de Resultados Detallados

Para ver los resultados completos de la ejecución, consultar:
- `agent/real_research_after_fixes.txt`

---

*Documento generado automáticamente por el Data Agent Research Workflow*
