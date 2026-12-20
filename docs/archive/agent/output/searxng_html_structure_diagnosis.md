# DIAGNOSIS DE ESTRUCTURA HTML - SEARXNG

**Fecha:** Generado automáticamente  
**Consulta:** `libros+de+reposteria`  
**URL:** `http://localhost:8081/search?q=libros+de+reposteria`  
**Estado HTTP:** 200 OK  
**Tamaño HTML:** 25760 bytes  

---

## 1. HTML OBSERVADO

El archivo de HTML crudo se guardó en:
```
output/searxng_raw_html.txt (25760 bytes)
```

El HTML completo contiene:
- `<head>` con metadata, CSS, scripts
- `<body>` con controles de filtro y resultados (si los hay)

---

## 2. SELECTORES ACTUALES (del parser TrailSearch)

| Selector | Estado | Observaciones |
|----------|--------|---------------|
| `div.result_inner` | ✗ NO ENCONTRADO | No coincide con HTML actual |
| `.result-item` | ✗ NO ENCONTRADO | Clase no presente |
| `.answer` | ✗ NO ENCONTRADO | No hay respuestas formatadas |
| `h3.result-title` | ✗ NO ENCONTRADO | No se encuentra h3 con esta clase |

---

## 3. ANÁLISIS DE CLASES CSS PRESENTES

Buscando clases comunes en motores de búsqueda:

  - `autocomplete hide_if_nojs`
  - `category category_button `
  - `category category_button selected`
  - `category_name`
  - `hide_if_nojs`
  - `ionicon sxng-icon-set-big`
  - `language`
  - `link_on_top_about`
  - `link_on_top_preferences`
  - `no-js theme-auto center-alignment-no`
  - `results_endpoint`
  - `search_box`
  - `search_categories`
  - `search_filters`
  - `show_if_nojs`
  - `sxng-icon-set-big`

---

## 4. COMPARACIÓN DETALLADA

### Selectores Esperados vs. Reality

| Elemento Esperado | Selector Original | Encontrado en HTML Actual? |
|-------------------|-------------------|-----------------------------|
| Contenedor de resultado principal | `div.result_inner` | NO ✗ |
| Títulos de resultados | `<h3>` o `.result-title` | ? (requiere inspección) |
| Enlaces de URL | `<a href=...>` dentro de result | Depende de estructura |
| Snippets/descripciones | `div.result_snippet` | NO encontrado |

---

## 5. CAUSA RAÍZ PROBABLE

**Diagnóstico:**
- SearXNG ha modificado su interfaz interna entre la versión utilizada anteriormente y actualmente
- Las clases CSS `.result_inner`, `.answer`, etc. han sido eliminadas o renombradas
- El backend de DuckDuckGo (u otro provider) cambia la estructura de renderizado dinámicamente

**Evidencia:**
- HTML size: {html_size} bytes (no está vacío, hay contenido)
- No se encuentran contenedores de resultados con el selector actual
- La estructura parece ser de UI genérica sin resultados específicos

---

## 6. PROPUESTA DE CORRECCIÓN

### Opción A: Usar Selector Alternativo

Cambiar parser para buscar en patrones genéricos:

```python
# En lugar de: div.result_inner
# Usar: elementos con class que contengan "result" OR buscar por posición

soup = BeautifulSoup(html, "html.parser")
results = []

# Buscar todos los enlaces que parezcan resultados (no navegación)
for elem in soup.find_all("a"):
    href = elem.get("href", "")
    text = elem.get_text(strip=True)[:100]
    
    # Filtrar navegación interna vs enlaces externos de búsqueda
    if "search?q=" not in href and "login" not in href:
        # Potencial resultado de búsqueda
        results.append({
            "url": href,
            "title": text.strip()[:80],  # Título del enlace
        })
```

### Opción B: Usar API REST alternativa (si existe)

Algunas versiones de SearXNG ofrecen endpoint JSON directo:

```python
# Probar GET con headers específicos
import httpx, json
response = httpx.get(
    "http://localhost:8081/search?q=test",
    headers={"Accept": "application/json"}
)
if response.status_code == 200:
    results = response.json()
```

### Opción C: MetaGer como Fallback (como plan B mencionado)

Si SearXNG no devolv resultados, usar Metager o DuckDuckGo directamente.

---

## 7. PRÓXIMOS PASOS RECOMENDADOS

1. **Inspeccionar HTML crudo** en `output/searxng_raw_html.txt` manualmente para identificar estructura exacta
2. **Identificar nuevo selector** basado en clases CSS presentes en lista del punto 3
3. **Actualizar parser** con nuevo selector antes de cualquier implementación
4. **Pruebas exhaustivas** con queries diferentes después del cambio

---

## 8. ARCHIVOS RELACIONADOS

| Archivo | Propósito | Estado |
|---------|-----------|--------|
| `output/searxng_raw_html.txt` | HTML crudo para inspección manual | Generado |
| `app/services/research/trailsearch_adapter.py` | Parser actual con selector incorrecto | Requiere actualización |

---

**Generado:** Automáticamente por diagnóstico de estructura HTML  
**Estado:** DIAGNOSTICO COMPLETADO - Esperando autorización para actualizar parser
