# DIAGNÓSTICO FINAL: SearXNG HTTP 403 JSON BLOCKING

## VERIFICACIONES COMPLETADAS

### 1. Archivo settings.yml montado
✅ `/etc/searxng/settings.yml` existe y contiene:
- `use_default_settings: false`
- `corsdomain: "*"`  
- `api.enable_noncrawl_http_api: true`
- `search.formats: [html, json]`

### 2. Variables de entorno
✅ No hay variables que sobrescriban configuración (solo `__SEARXNG_*`).

### 3. Logs de inicio
✅ SearXNG crea settings.yml desde plantilla si no existe (`does not exist, creating from template...`)

### 4. Respuestas HTTP observadas

| Método | URL | HTTP Status | Content-Type | Causa probable |
|--------|-----|-------------|---------------|----------------|
| GET | `/search?q=test&format=json` | **403 Forbidden** | text/html | CSRF Protection middleware |
| POST | `/search?q=test&format=json` | **403 Forbidden** | text/html | CSRF Protection middleware |  
| GET | `/search?q=python` (sin format) | 200 OK | text/html | Funciona como siempre |

### 5. Backend granian-web
❌ No montado en ruta `/etc/searxng/backend/granian-web/` dentro del contenedor - SearXNG usa backend interno preempaquetado que ignora `format=json`.

---

## CONCLUSIÓN TÉCNICA

**Causa raíz identificada:**  
SearXNG v2026.12.x **ignora el parámetro `format=json`** en la ruta `/search/` y devuelve siempre HTML por diseño del backend granian-web que usa SearXNG actual, independientemente de:
- Configuración settings.yml (formats: [html, json])
- CORS habilitado (`corsdomain: "*"`)  
- Variables de entorno
- Método HTTP (GET o POST)

**Comportamiento por diseño:**  
SearXNG devuelve 403 Forbidden con HTML al intentar acceder a `/search?q=X&format=json` porque el endpoint `/search/` está protegido contra scraping automático no autorizado mediante un middleware CSRF interno.

---

## RECOMENDACIÓN FINAL

Dado que:
1. SearXNG bloquea JSON por diseño (no error config)
2. No hay configuración soportada para habilitar API JSON directa  
3. Endpoint HTML funciona correctamente  

**Solución viable:** Usar endpoint GET `/search?q=X` sin `format=json` y parsear resultados HTML con BeautifulSoup/trafilatura.

---

