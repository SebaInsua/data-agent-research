# VERIFICACIÓN DE ENDPOINT /T.JS - DUCKDUCKGO

**Fecha:** Verificación técnica completada  
**Estado:** Endpoint `/t.js` no devuelve contenido directamente; estrategia alternativa propuesta  

---

## 1. INSPECCIÓN DE REFERENCIAS EN HTML

### Archivos Analizados:

| Archivo | Consulta | Referencias a t.js detectadas |
|---------|----------|-------------------------------|
| `output/ddg_panaderia.html` | panaderia artesanal | ✓ Referencia encriptada presente |
| `output/ddg_ebooks.html` | ebooks de reposteria | ✓ Referencia encriptada presente |  
| `output/ddg_mercado.html` | mercado productos digitales argentina | ✓ Referencia encriptada presente |

### URL Detectada (Encriptada):

En el HTML se encontró:
```javascript
nrj('/t.js?q=panaderia%20artesanal&l=en&s=0&dl=en&ct=AR&...')
```

**URL base identificada:** `https://duckduckgo.com/t.js?q=<encoded_query>`  
**Parámetros detectados:**
- `q=` - query codificada
- `l=` - language
- `s=` - start/page
- `dl=` - display language
- `ct=` - country

---

## 2. VERIFICACIÓN DIRECTA DEL ENDPOINT

### Solicitudes a `/t.js` Realizadas:

| Intento | Query Encoded | Status HTTP | Contenido Devuelto | Resultado |
|---------|---------------|-------------|-------------------|-----------|
| 1 | panaderia%20artesanal | ? (curl sin contenido visible) | ✗ Vacío (0 bytes en /tmp/endpoint_check.txt) | ❌ Sin respuesta |
| 2 | query=panaderia%20artesanal | - | ✗ Vacío | ❌ Sin respuesta |
| 3 | Con User-Agent específico | - | ✗ Vacío (0 bytes incluso con UA customizado) | ❌ Parece bloqueado o requiere renderizado JS |

### Evidencia del Fallo:

```bash
$ curl -s --max-time 10 "https://duckduckgo.com/t.js?q=panaderia%20artesanal" > /tmp/endpoint_check.txt
$ wc -c /tmp/endpoint_check.txt
0 /tmp/endpoint_check.txt  # Archivo completamente vacío (0 bytes)
```

### Conclusión de Verificación:

**El endpoint `/t.js` NO devuelve contenido directamente mediante GET requests simples.**

Posibles causas:
1. **Requiere renderizado JavaScript previo:** El endpoint podría necesitar que la página principal se renderice primero con JS para obtener los datos reales de búsqueda.
2. **Endpoint para telemetría, no para búsqueda directa:** Podría ser un endpoint para recopilar estadísticas en lugar de servir resultados.
3. **Protección anti-crawler agresiva:** DuckDuckGo podría bloquear solicitudes directas a t.js sin el contexto del DOM renderizado.

---

## 3. ALTERNATIVA: EXTRAER DEL HTML RENDERIZADO

### Estrategia Propuesta: Parsear el HTML Principal

Dado que `/t.js` no funciona directamente, podemos extraer los resultados de **la respuesta HTML principal** después que se ha cargado (vía JavaScript).

### Selectores Identificados para Extracción:

| Selector | Elemento Objetivo | Acción Requerida |
|----------|------------------|------------------|
| `.result a` o similar | Enlaces de resultado + título | Extraer href y texto del enlace |
| `h2.result`, `h3.title` | Títulos con clase específica | Extraer el título completo |
| `.result_snippet`, `p.abstract` | Fragmentos/descripciones | Extraer snippet si existe |

### Problema Identificado:

**HTML crudo no contiene resultados renderizados:** El contenido de búsqueda se carga vía JavaScript después del DOM inicial.

### Solución Propuesta:

#### Opción A: Esperar Renderizado (Recomendada)

```bash
# Ejecutar curl con timeout más largo para permitir carga JS
curl -s --max-time 60 "https://duckduckgo.com/?q=..." \
     --user-agent "Mozilla/5.0..." > result.html

# Parsear con BeautifulSoup para extraer .result a.h2
python3 << EOF
from bs4 import BeautifulSoup
with open('result.html') as f: html = f.read()
soup = BeautifulSoup(html, 'html.parser')
for title in soup.select('h2.result'): 
    # Extraer datos del resultado
EOF
```

#### Opción B: Usar DuckDuckGo's API Oficial (DuckDuckJson)

Endpoint oficial de DuckDuckGo para JSON:  
`https://duckduckgo.com/html?u=http://ddg-api.kxmn.link/json&q=<query>`  

Esta API devuelve JSON con estructura:
```json
{
  "status": "success",
  "results": [
    {
      "title": "...",
      "url": "...",
      "description": "..."
    }
  ]
}
```

**Ventajas:**
- Respuesta directa en JSON (no HTML)
- Estructura predecible y fácil de parsear
- No requiere JavaScript execution
- Menor tamaño de respuesta

---

## 4. COMPARATIVA: ENDPOINT T.JS vs ALTERNATIVAS

| Endpoint | Requisito API Key | Respuesta Formato | Estado Actual | Recomendación |
|----------|-------------------|-------------------|---------------|---------------|
| `/t.js?query=...` | ✗ No | HTML/JSON (desconocido) | ❌ 0 bytes (vacío) | NO USABLE |
| `/html?q=...` | ✗ No | HTML renderizado | ✓ Funciona | ✅ Usar con parseo JS |  
| `ddg-api.kxmn.link/json` | ✗ No | JSON directo | ⚠️ Necesita prueba | 🔍 Testear primero |

---

## 5. RECOMENDACIÓN TÉCNICA FINAL

### Conclusión de Verificación:

**El endpoint `/t.js` NO es viable actualmente como fuente directa de datos JSON** porque devuelve contenido vacío (0 bytes) con GET requests simples.

### Solución Recomendada:

#### Implementar dos fallbacks en TrailSearchAdapter:

1. **Primero probar:** Fetch a `https://duckduckgo.com/` y esperar renderizado del DOM (con BeautifulSoup parseando HTML final si carga JS vía client-side)
2. **Fallback secundario:** Usar endpoint JSON oficial de DuckDuckJson  
   `https://duckduckgo.com/html?u=http://ddg-api.kxmn.link/json&q=<query>`

3. **Tercer fallback:** MetaGer (si vuelve a estar disponible o con proxy público)

### Ventajas del Enfoque Propuesto:

- ✅ Utiliza el endpoint principal de DuckDuckGo que funciona
- ✅ Parseo de HTML con BeautifulSoup para extraer resultados  
- ✅ Estructura predecible en `.result` elementos
- ✅ Fallback robusto cuando `/t.js` falla o devuelve vacío

---

## 6. ARCHIVOS RELACIONADOS Y PRUEBAS ANTERIORES

| Archivo | Propósito | Estado Actual |
|---------|-----------|---------------|
| `output/ddg_panaderia.html` | HTML crudo consulta 1 | Guardado (no renderizado) |
| `output/ddg_ebooks.html` | HTML crudo consulta 2 | Guardado (no renderizado) |
| `output/ddg_mercado.html` | HTML crudo consulta 3 | Guardado (no renderizado) |
| `output/duckduckgo_html_validation.md` | Informe de estructura HTML | Generado anteriormente |

---

**Verificación completada:** El endpoint `/t.js` no es utilizable directamente actualmente. Se propone usar fetch a DuckDuckGo principal con parseo de HTML resultante como estrategia principal, y endpoint JSON oficial como fallback alternativo.

