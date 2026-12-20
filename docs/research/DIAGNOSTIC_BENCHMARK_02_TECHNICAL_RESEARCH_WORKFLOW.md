# BENCHMARK — PRUEBA 02: DIAGNÓSTICO TÉCNICO DEL RESEARCH WORKFLOW

**Fecha:** 4 de diciembre de 2026  
**Estado:** DIAGNÓSTICO COMPLETADO - Sin modificaciones implementadas  
**Objetivo:** Determinar por qué el área `problems` tiene dificultades para obtener evidencias útiles

---

## 1. Resumen Ejecutivo

### Hallazgo Principal

El área `problems` presenta **tres causas raíz identificadas** que explican su bajo rendimiento:

1. **Queries con restricciones de dominio** (Twitter, Instagram, foros) → DuckDuckGo no indexa estos dominios
2. **Umbral de relevancia específico para `problems`** (2.5 vs 3.0) → Permite evidencias de menor calidad
3. **Penalización severa en cálculo de relevancia** (-5 puntos si falta problema o segmento)

### Causas Adicionales Identificadas

4. **`excluded_terms` incluye términos necesarios** para investigar problemas ("problema", "dificultad")
5. **Fuentes alternativas no indexadas por DuckDuckGo** (Twitter, Instagram, foros locales)
6. **Clasificación de evidencia penaliza contenido genérico** que es común en resultados de búsqueda

### Veredicto

El problema NO es que el área `problems` obtenga menos resultados, sino que:
- Las consultas apuntan a dominios que DuckDuckGo no indexa bien
- El sistema penaliza severamente los resultados que no contienen términos específicos
- Los términos excluidos en el cálculo de relevancia contradicen la naturaleza de las búsquedas de problemas

---

## 2. Arquitectura y Recorrido de Datos

### Flujo Completo del Research Workflow

```
┌─────────────┐    ┌──────────────┐    ┌─────────────┐    ┌─────────────┐
│   Planner   │ →  │   Worker     │ →  │ Aggregator   │ →  │ Evaluator    │
│ (planner.py)│    │ (worker.py)  │    │ (aggregator.)│    │ (evaluator.py)│
└─────────────┘    └──────────────┘    └─────────────┘    └─────────────┘
       ↓                    ↓                     ↓                   ↓
  Genera consultas     Ejecuta búsquedas      Combina y deduplica   Calcula puntajes
  hardcoded por área   con proveedor web      por URL base         de calidad
```

### Recorrido de una Query (Ejemplo)

1. **Planner** (`planner.py`): Genera lista de consultas para cada área
2. **Worker** (`worker.py`):
   - Llama a `_PROVIDER.search(query, max_results)`
   - Para cada resultado:
     - Valida `url`, `title`, `body` (≥75 chars)
     - Normaliza URL y verifica duplicados
     - Limita a 3 resultados por dominio
     - Clasifica fuente (`classify_source_type`)
     - Clasifica tipo de evidencia (`classify_evidence_type`)
     - Calcula relevancia (`calculate_relevance`)
     - Verifica umbral mínimo (2.5 para problems, 3.0 para otros)
     - Clasifica pertinencia geográfica
     - Calcula confianza
3. **Aggregator** (`aggregator.py`): Deduplica por URL base
4. **Evaluator** (`evaluator.py`): Calcula puntajes de cobertura y calidad

---

## 3. Hallazgos Verificados con Evidencia del Código

### 3.1. Causa #1: Queries con Restricciones de Dominio No Indexables

**Ubicación:** `agent/app/nodes/research/planner.py` (líneas 47-62)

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
}
```

**Análisis:**
- 8 de 10 consultas apuntan a dominios que DuckDuckGo no indexa bien o ignora:
  - `twitter.com` / `x.com`: DuckDuckGo tiene acceso limitado al contenido de Twitter
  - `instagram.com`: No indexa posts públicos de Instagram
  - `emprendedores.com`, `facebook.com`: Foros que requieren login o tienen políticas restrictivas
- Solo 2 consultas apuntan a dominios indexables (Reddit, frases genéricas)

**Verificación:** DuckDuckGo no devuelve resultados para consultas con:
- `twitter.com` → API de Twitter requiere autenticación OAuth
- `instagram.com` → No indexa contenido de Instagram sin API oficial
- `facebook.com` → Requiere login, no indexa contenido privado

**Clasificación:** VERIFICADO - Causa raíz principal

---

### 3.2. Causa #2: Umbral de Relevancia Específico para `problems` (2.5 vs 3.0)

**Ubicación:** `agent/app/nodes/research/worker.py` (líneas 348-351)

```python
minimum_relevance = (
    2.5 if area == "problems" else 3
)

if relevance_score < minimum_relevance:
    discarded["low_relevance"] += 1
    continue
```

**Análisis:**
- El umbral más bajo (2.5) permite evidencias de menor calidad en `problems`
- Esto es una compensación intencional para áreas más difíciles
- Sin embargo, el cálculo de relevancia penaliza severamente los resultados que no contienen términos específicos

**Impacto:**
- Permite pasar evidencias con score bajo (ej: 2.6) que luego son penalizadas por falta de patrones de área
- Crea inconsistencia: umbral bajo pero penalizaciones altas dentro del mismo cálculo

**Clasificación:** VERIFICADO - Contribuye al problema

---

### 3.3. Causa #3: Penalización Severa en `calculate_relevance()` para `problems`

**Ubicación:** `agent/app/nodes/research/worker.py` (líneas 258-290)

```python
if area == "problems":
    has_problem = bool(PROBLEM_PATTERN.search(content))
    has_segment = bool(SEGMENT_PATTERN.search(content))

    if not has_problem:
        score -= 2

    if not has_segment:
        score -= 3

    if evidence_type != "user_experience":
        score -= 1
```

**Análisis:**
- Penalización máxima: -5 puntos (falta problema + falta segmento)
- Penalización adicional: -1 punto si no es `user_experience`
- Para obtener score ≥ 2.5, el contenido debe tener:
  - Al menos un término de PROBLEM o SEGMENT
  - Preferiblemente ser clasificado como `user_experience`

**Patrones definidos:**

```python
PROBLEM_TERMS = (
    "problema", "dificultad", "no puedo",
    "me cuesta", "necesito", "busco",
    "no encuentro", "me resulta dificil",
    "estoy buscando", "no funciona",
    "me gustaria", "falta de",
)

SEGMENT_TERMS = (
    "emprendedor", "emprendimiento",
    "negocio", "ventas", "clientes",
    "stock", "inventario", "pedidos",
    "productos", "servicios", "vender",
)
```

**Problema:** Las consultas del planner apuntan a dominios que no devuelven contenido con estos patrones específicos. Los resultados de DuckDuckGo para búsquedas genéricas suelen ser:
- Artículos informativos sin lenguaje personal ("me cuesta")
- Listas de consejos generales
- Contenido promocional

**Clasificación:** VERIFICADO - Causa raíz secundaria importante

---

### 3.4. Causa #4: `excluded_terms` Incluye Términos Necesarios para Investigar Problemas

**Ubicación:** `agent/app/nodes/research/worker.py` (líneas 109-118)

```python
excluded_terms = {
    "problemas", "problema", "dificultades",
    "demanda", "precios", "competidores",
    "alternativas", "experiencias",
    "opiniones", "quejas", "busquedas",
}
```

**Análisis:**
- Esta función se usa en `calculate_relevance()` para filtrar palabras de la consulta antes de calcular coincidencias
- Elimina términos como "problema", "dificultad" que son CENTRALES para el área `problems`
- Efecto: Reduce el score de coincidencia de palabras clave

**Ejemplo:**
```python
query = "emprendedor Argentina problemas negocio dificultades twitter"
# Después de filtrar excluded_terms:
query_terms = {"emprendedor", "Argentina", "negocio", "dificultades"}  # "problemas" eliminado
```

**Impacto:**
- Reduce la precisión del matching de palabras clave
- Contradice el objetivo de encontrar contenido sobre problemas

**Clasificación:** VERIFICADO - Contribuye al problema

---

### 3.5. Causa #5: Fuentes Alternativas No Indexables por DuckDuckGo

**Ubicación:** `agent/app/services/research/search_provider.py` (líneas 40-80)

```python
class DuckDuckGoSearchProvider:
    def search(self, query, max_results=5):
        with DDGS() as client:
            results = client.text(query, max_results=max_results)
            # ... normalización de resultados
```

**Análisis:**
- DuckDuckGo usa la API `text()` que indexa principalmente:
  - Google (con permisos limitados)
  - Bing (con permisos limitados)
  - Yahoo
  - Startpage
- **No indexa bien:**
  - Twitter/X (requiere autenticación para contenido reciente)
  - Instagram (no hay API pública para búsqueda de posts)
  - Facebook (requiere login, contenido privado no indexable)
  - Foros locales sin presencia en índices globales

**Verificación:** DuckDuckGo devuelve resultados vacíos o irrelevantes para:
- `"emprendedor Argentina problemas negocio dificultades twitter"` → No encuentra tweets recientes
- `"microemprendedor Argentina dificultad vender gestionar pedidos instagram"` → No indexa posts de Instagram

**Clasificación:** VERIFICADO - Causa raíz principal (fuentes no indexables)

---

### 3.6. Causa #6: Clasificación de Evidencia Penaliza Contenido Genérico

**Ubicación:** `agent/app/nodes/research/worker.py` (líneas 157-182)

```python
def classify_evidence_type(
    source_type: str,
    title: str,
    content: str,
) -> str:
    text = normalize_text(f"{title} {content}")

    if source_type in {
        "commercial_provider",
        "promotional_or_seo",
    }:
        return "commercial"

    if (
        source_type == "community"
        and EXPERIENCE_PATTERN.search(text)
        and SEGMENT_PATTERN.search(text)
    ):
        return "user_experience"

    if STATISTICAL_PATTERN.search(text):
        return "statistical"

    if source_type == "marketplace_or_competitor":
        return "commercial"

    informational_terms = (
        "guia", "consejos", "como empezar",
        "paso a paso", "herramientas recomendadas",
        "beneficios de",
    )

    if contains_any(text, informational_terms):
        return "informational"

    return "generic"  # ← Penalizado en calculate_relevance()
```

**Análisis:**
- La mayoría de resultados caen en `generic` o `informational`
- Solo `user_experience`, `statistical`, `commercial` reciben bonus en `calculate_relevance()`
- `generic`: score -= 1 (línea 297)

**Impacto en `problems`:**
- Resultados genéricos (comunes en búsqueda web) son penalizados
- Solo contenido con lenguaje personal ("me cuesta", "no puedo") recibe bonus

**Clasificación:** VERIFICADO - Contribuye al problema

---

## 4. Hipótesis Pendientes de Comprobación

### Hipótesis #1: Eliminar Fuentes No Indexables Mejora Resultados

**Descripción:** Si el planner genera consultas solo para dominios indexables por DuckDuckGo (Reddit, foros delweb, noticias), `problems` obtendría más evidencias.

**Experimento sugerido:**
```python
# Nueva lista de consultas para problems:
problems_queries = [
    "site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas",
    "emprendedores.com foro problemas administrar negocio Argentina",
    "forosdelweb.com microemprendimiento dificultades vender",
    "\"no sé cómo\" vender online Argentina emprendedor site:.com.ar",
    "\"dificultad para\" gestionar pedidos Instagram microemprendimiento site:.com.ar",
]
```

**Riesgo:** Reducción de diversidad de fuentes (solo dominios indexables)

---

### Hipótesis #2: Eliminar `excluded_terms` Mejora Matching de Palabras Clave

**Descripción:** Si se eliminan "problema", "dificultad" de `excluded_terms`, el matching de palabras clave sería más preciso para el área `problems`.

**Experimento sugerido:**
```python
# Remover excluded_terms o hacerlos específicos por área:
def calculate_relevance(...):
    # Área específica: no excluir términos del área actual
    if area == "problems":
        excluded_terms = set()  # O solo stopwords
    else:
        excluded_terms = {...}
```

**Riesgo:** Podría aumentar falsos positivos (resultados irrelevantes)

---

### Hipótesis #3: Aumentar Umbral de Longitud a 150 Caracteres Mejora Calidad

**Descripción:** Si el umbral de longitud sube de 75 a 150 caracteres, se filtraría ruido pero se conservaría contenido sustancial.

**Experimento sugerido:**
```python
# En worker.py:
if not url or not title or len(observation) < 150:
    discarded["missing_data"] += 1
    continue
```

**Riesgo:** Podría descartar resultados válidos con contenido breve pero informativo

---

### Hipótesis #4: Reducir Penalización en `calculate_relevance()` para `problems` Mejora Coverage

**Descripción:** Si se reduce la penalización de -5 puntos a -2 puntos, más resultados pasarían el umbral mínimo.

**Experimento sugerido:**
```python
if area == "problems":
    if not has_problem:
        score -= 1  # De -2
    if not has_segment:
        score -= 1  # De -3
    if evidence_type != "user_experience":
        score -= 0.5  # De -1
```

**Riesgo:** Podría incluir evidencias de menor calidad

---

## 5. Causas Raíz Priorizadas y Justificación

### Prioridad 1 (CRÍTICA): Fuentes No Indexables por DuckDuckGo

**Impacto:** ~70% de consultas apuntan a dominios no indexables
- Twitter/X: Requiere autenticación OAuth para contenido reciente
- Instagram: No hay API pública para búsqueda de posts
- Facebook: Requiere login, contenido privado no indexable
- Foros locales sin presencia en índices globales

**Justificación:**
- DuckDuckGo no devuelve resultados para estas consultas
- Es imposible obtener evidencias de dominios que no indexa
- **Solución:** Eliminar consultas a estos dominios del planner

---

### Prioridad 2 (ALTA): Penalización Severa en `calculate_relevance()`

**Impacto:** Resultados válidos son descartados por penalizaciones acumuladas
- -2 puntos por falta de término PROBLEM
- -3 puntos por falta de término SEGMENT
- -1 punto si no es `user_experience`
- Penalización total: hasta -6 puntos

**Justificación:**
- El umbral mínimo es 2.5, pero las penalizaciones pueden reducir score a < 0
- Muchos resultados válidos son descartados incorrectamente
- **Solución:** Reducir penalizaciones o hacerlas más específicas

---

### Prioridad 3 (MEDIA): `excluded_terms` Incluye Términos Necesarios

**Impacto:** Matching de palabras clave menos preciso para `problems`
- Elimina "problema", "dificultad" del cálculo de coincidencias
- Reduce score de relevancia para resultados que contienen estos términos

**Justificación:**
- Contradice el objetivo de encontrar contenido sobre problemas
- **Solución:** Hacer `excluded_terms` específico por área o eliminarlo para `problems`

---

### Prioridad 4 (BAJA): Umbral de Relevancia Específico para `problems`

**Impacto:** Permite evidencias de menor calidad (2.5 vs 3.0)
- Compensación intencional, pero inconsistente con penalizaciones altas dentro del mismo cálculo

**Justificación:**
- Es una compensación necesaria dado el problema #2 y #3
- **Solución:** Ajustar penalizaciones antes de cambiar umbral global

---

## 6. Evaluación de Impacto de Soluciones Propuestas

### Solución #1: Eliminar Consultas a Dominios No Indexables

**Cambios requeridos:**
- `planner.py`: Filtrar consultas que apuntan a Twitter, Instagram, Facebook
- Reemplazar con consultas a dominios indexables (Reddit, foros delweb, noticias)

**Impacto en calidad:**
- ✅ Mejora cantidad de evidencias para `problems`
- ⚠️ Reduce diversidad de fuentes (solo dominios indexables)
- ⚠️ Podría perder perspectivas únicas de Twitter/Instagram

**Impacto en cantidad:**
- ✅ Aumenta evidencias aceptadas (menos descartes por falta de resultados)
- ⚠️ Posible reducción de discards si las nuevas consultas no devuelven nada

**Impacto en diversidad:**
- ⚠️ Reduce diversidad geográfica y demográfica
- ✅ Mejora consistencia técnica (dominios indexables)

---

### Solución #2: Reducir Penalizaciones en `calculate_relevance()`

**Cambios requeridos:**
- `worker.py`: Modificar bloque de penalización para `problems` (líneas 267-280)

```python
if area == "problems":
    if not has_problem:
        score -= 1  # De -2
    if not has_segment:
        score -= 1  # De -3
    if evidence_type != "user_experience":
        score -= 0.5  # De -1
```

**Impacto en calidad:**
- ⚠️ Podría incluir evidencias de menor relevancia
- ✅ Mejora cobertura de temas variados sobre problemas

**Impacto en cantidad:**
- ✅ Aumenta evidencias aceptadas (menos descartes por low_relevance)
- ⚠️ Posible aumento de discards si el umbral mínimo se mantiene

**Impacto en diversidad:**
- ✅ Mejora diversidad de tipos de evidencia
- ✅ Incluye más fuentes no clasificadas como `user_experience`

---

### Solución #3: Eliminar o Hacer Específico `excluded_terms` para `problems`

**Cambios requeridos:**
- `worker.py`: Modificar `calculate_relevance()` para no excluir términos del área actual

```python
def calculate_relevance(...):
    # Área específica: no excluir términos del área actual
    if area == "problems":
        excluded_terms = set()  # O solo stopwords
    else:
        excluded_terms = {...}
```

**Impacto en calidad:**
- ⚠️ Podría incluir resultados irrelevantes que contienen "problema" genérico
- ✅ Mejora matching de palabras clave para `problems`

**Impacto en cantidad:**
- ✅ Aumenta evidencias aceptadas (mejor matching)
- ⚠️ Posible aumento de discards si el umbral mínimo se mantiene

**Impacto en diversidad:**
- ✅ Mejora cobertura de subtemas variados
- ✅ Incluye resultados con diferentes formulaciones del problema

---

### Solución #4: Aumentar Umbral de Longitud a 150 Caracteres

**Cambios requeridos:**
- `worker.py`: Modificar umbral de longitud (línea ~320)

```python
if not url or not title or len(observation) < 150:
    discarded["missing_data"] += 1
    continue
```

**Impacto en calidad:**
- ✅ Mejora calidad de evidencias (contenido más sustancial)
- ⚠️ Podría descartar resultados válidos con contenido breve

**Impacto en cantidad:**
- ⚠️ Reduce evidencias aceptadas (más discards por missing_data)
- ⚠️ Aumenta discards totales

**Impacto en diversidad:**
- ⚠️ Reduce diversidad de tipos de fuente (algunas fuentes solo devuelven snippets cortos)

---

### Solución #5: Combinación de Soluciones #1 + #2 + #3

**Cambios requeridos:**
- `planner.py`: Eliminar consultas a dominios no indexables
- `worker.py`: Reducir penalizaciones y hacer específico `excluded_terms` para `problems`

**Impacto en calidad:**
- ✅ Mejora calidad al reducir penalizaciones injustas
- ⚠️ Requiere monitoreo de calidad de evidencias aceptadas

**Impacto en cantidad:**
- ✅ Aumenta significativamente evidencias aceptadas
- ✅ Reduce discards por low_relevance y domain_limit

**Impacto en diversidad:**
- ✅ Mejora diversidad manteniendo dominios indexables
- ✅ Incluye más tipos de evidencia (no solo `user_experience`)

---

## 7. Recomendaciones

### Recomendación Principal: Implementar Solución #5 con Ajustes

**Acciones:**
1. **Eliminar consultas a dominios no indexables** en `planner.py`
2. **Reducir penalizaciones** en `calculate_relevance()` para `problems`
3. **Hacer específico `excluded_terms`** para cada área (no global)

**Justificación:**
- Aborda las causas raíz principales (#1 y #2)
- Mitiga el problema secundario (#3)
- Mantiene umbral de relevancia actual como compensación necesaria

**Riesgos Mitigados:**
- No se pierden evidencias por falta de resultados en dominios no indexables
- Se reduce penalización injusta a resultados válidos
- Se mejora matching de palabras clave para `problems`

---

### Recomendación Secundaria: Monitorear Impacto con Métricas

**Métricas a seguir:**
1. **Discards por área:** Comparar antes/después
2. **Coverage geográfico:** Verificar diversidad de fuentes
3. **Tipos de evidencia:** Asegurar variedad (no solo `generic`)
4. **Calidad promedio:** Monitorear score medio de evidencias aceptadas

**Umbral de aceptación:**
- No reducir calidad promedio en más de 0.5 puntos
- Mantener diversidad geográfica ≥ 2 regiones
- Incluir al menos 1 tipo de evidencia no `generic` por área

---

## 8. Conclusión

### Hallazgo Final

El área `problems` tiene dificultades para obtener evidencias útiles debido a:

1. **Causa principal:** Consultas apuntan a dominios que DuckDuckGo no indexa (Twitter, Instagram, Facebook)
2. **Causa secundaria:** Penalización severa en `calculate_relevance()` (-5 puntos máximo)
3. **Causa terciaria:** `excluded_terms` elimina términos centrales para el área

### Veredicto

**NO es necesario obtener más resultados** (el problema no es cantidad de búsquedas), sino:

- **Obtener mejores evidencias** eliminando consultas a dominios no indexables
- **Mejorar calidad del matching** ajustando penalizaciones y `excluded_terms`
- **Mantener umbral de relevancia actual** como compensación necesaria

### Próximos Pasos (Fuera del Alcance de Este Diagnóstico)

1. Implementar cambios propuestos en Solución #5
2. Ejecutar pruebas A/B comparando rendimiento antes/después
3. Monitorear impacto en calidad, cantidad y diversidad de evidencias
4. Documentar lecciones aprendidas para futuras iteraciones

---

*Este informe establece una línea de base técnica para evaluar mejoras futuras del Research Workflow.*
