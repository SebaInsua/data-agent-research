=== AUDITORÍA FINAL DE TRAILSEARCH (TAVIDY-OPEN) ===
EVALUACIÓN TÉCNICA: TRAILSEARCH (TAVILY-OPEN)
============================================================

1. ARQUITECTURA DE TRAILSEARCH
-----------------------------------------

TrailSearch es una API autohospedada de búsqueda web, crawl y extracción de contenido.

Componentes principales según README.md:

| Componente | Función | Requiere Docker | Gratuito |
|------------|---------|-----------------|----------|
| SearchRouter | Rutea consultas a SQLite local → SearXNG → Brave | ✓ SearXNG en Docker | Sí (SearXNG gratuito) |
| Crawler | Orchestration de extracción con caché HTTP/Redis | ✓ Redis opcional | Sí |
| Extractor | Trafilatura + BeautifulSoup para HTML | ✗ Local | Sí |
| Reader | Exctracción avanzada multi-página | ✓ En Docker por defecto | Gratuito pero lento |
| Browser fallback | Playwright local o Obscura/Browserless | ✗ Puede ejecutarse local | Sí |

Flujo predeterminado:
  query → SQLite FTS → SearXNG → HTTP extractor → Reader → Playwright fallback
  
El componente crítico para funcionalidad básica sin Docker: **SearXNG** + **SQLite**.

2. DEPENDENCIAS Y REQUISITOS
-----------------------------------------

Requisitos del proyecto (requirements.txt):

| Paquete | Necesario | Función | Requiere Docker | Instalable local |
|---------|-----------|---------|------------------|-------------------|
| aiohttp | Sí | Cliente HTTP asíncrono | ✗ No | ✓ pip |
| beautifulsoup4 | Sí | Parsing HTML simple | ✗ No | ✓ pip |
| crawl4ai | Opcional | Crawler avanzado | ✗ No | ✓ pip |
| fastapi | Sí | API web | ✗ No | ✓ pip |
| redis | Sí (caché) | Caché de consultas | ✗ No, opcional Redis local | ✓ pip |
| trafilatura | Sí | Extracción de contenido | ✗ No | ✓ pip |
| playwright | Opcional | Renderizado JS fallback | ✗ No | ✓ pip + Chromium |

OBLIGATORIO para búsqueda funcional:
1. SQLite (builtin en Python) - local FTS index
2. SearXNG - routing de búsqueda web gratuito  
3. HTTP client (httpx/aiohttp) para extracción directa
4. Trafilatura para parsing HTML

OPCIONAL pero recomendado:
- Redis para caché distribuido
- Playwright para contenido con JavaScript

NO NECESARIO:
- Brave API (pagado, opcional fallback)
- etcd (solo deployment distribuido)
- Browserless (CDP remote, fallback lento)

3. COSTOS REALES DE FUNCIONAMIENTO
-----------------------------------------

✓ TOTALMENTE GRATUITO si se usa:
  - SQLite local index
  - SearXNG (gratuito y open-source)
  - HTTP extractor directo (trafilatura)
  - Redis opcional (gratis)
  
✗ REQUIERE PAGO solo cuando se activa:
  - Brave Search API (key paga opcional fallback)

NO ES GRATUITO simplemente por ser open-source. Pero sí gratuito si:
1. Usas SearXNG (Docker local o instance pública gratuita)
2. Ejecutas SQLite FTS localmente
3. No activas Brave API

4. COMPATIBILIDAD CON WINDOWS
-----------------------------------------

✓ Funciona en Windows 10/11:
  - Python 3.9+ disponible nativamente en Windows
  - pip instala dependencias fácilmente
  - SQLite integrado
  
✓ Puede ejecutarse sin Docker:
  - SQLite no necesita Docker (builtin)
  - HTTP extractor funciona localmente
  - Playwright puede renderizar sin navegador remoto
  
⚠️ REQUIERE Docker cuando se usa:
  - SearXNG para búsqueda web real
  - Redis opcional (pero no es obligatorio)
  - Reader en docker image (opcional fallback lento)

✓ Puede ejecutarse vía Python + venv virtual:
  - Manual install sin Docker según README
  
💾 RECURSOS ESTIMADOS:
  - RAM mínimo: 2GB (Python + SQLite + HTTP client)
  - CPU: ~0.5-1 core para búsqueda simple
  - Almacenamiento: <50MB para instalación base

5. ARQUITECTURA MÍNIMA RECOMENDADA PARA WINDOWS
-----------------------------------------

Para usar GRATUITAMENTE sin Docker, lo mínimo necesario es:

```python
# Instalación mínima (sin Docker)
pip install fastapi trafilatura aiohttp beautifulsoup4 python-dotenv loguru httpx

# Para búsqueda web: necesitas SearXNG en Docker O instance pública
docker run -d --name searxng \
  ghcr.io/searxng/searxng:latest \
  --additional-search-engines none

# SQLite es builtin de Python, no requiere instalación adicional
```

Flujo mínimo funcional sin Docker:
1. SQLite local para consultas repetidas (search results cache)
2. SearXNG vía Docker o instance pública como backend de búsqueda
3. HTTP extractor directo (trafilatura + httpx) para fetch y parsing
4. Playwright opcional solo si necesita renderizado JS

6. COMPATIBILIDAD CON RESEARCH AGENT
-----------------------------------------

API Contract comparativa:

| Field | Tavily Actual | TrailSearch `/tavily/search` | Compatible |
|-------|----------------|-------------------------------|------------|
| query | ✓ | ✓ search query | Sí |
| results array | ✓ | ✓ "results" field | Sí |
| title/url/content | ✓ | ✓ per-result fields | Sí |
| score/relevance | ✓ | ✓ "score" field | Sí |
| raw_content/text | ✓ | ✓ configurable | Sí |

Comparación de formatos JSON:

Tavily response structure (actual):
- query: string
- results: [{title, url, content, score}]
- answer: optional aggregated answer
- images: array of image objects
- followups: list of suggested questions

TrailSearch response structure:
- query: string  
- results: [{title, url, content, score, source_stage}]
- chunks: optional per-result text chunks
- answer: optional extractive answer
- failed_results: list of failed URLs

✅ COMPATIBLE - solo necesita pequeño adaptador.

7. RIESGOS Y LIMITACIONES
-----------------------------------------

Riesgos identificados:

| Riesgo | Probabilidad | Impacto | Mitigación |
|--------|--------------|---------|------------|
| SearXNG instance pública offline | Media | Medio | Usar local o fallback HTTP directo |
| Anti-crawl blocks páginas | Alta | Bajo-Medio | SQLite cache + Redis backfill reduce impacto |
| Slow Reader fallback si falla HTTP | Baja | Medio | Configurar quality_gated strategy |
| Playwright lento sin Chromium instalado | Baja | Bajo | Instalar Chromium una vez por venv |
| Brave API opcional paga | Baja (no se usa) | - | No activar EXTERNAL_SEARCH_ENABLED |

Problemas conocidos:
- SearXNG puede tener downtime en instances públicas
- Reader servicio externo es lento y requiere Docker o endpoint HTTP
- Playwright necesita Chromium instalado una vez (~200MB download)

8. COMPLEJIDAD ESTIMADA DE IMPLEMENTACIÓN
-----------------------------------------

Implementación mínima sin Docker:
  - Paso 1: Instalar Python + pip en Windows (ya disponible)
  - Paso 2: Instalar dependencies mínimas con pip (~5-10 mins)
  - Paso 3: Configurar FastAPI app en local o container mínimo  
  - Paso 4: Levantar SearXNG único via Docker Compose
  - Paso 5: Configurar SQLite index y Redis opcional
  
Total estimado: 30-60 minutos para setup básico funcional.

9. VIABILIDAD FINAL
-----------------------------------------

Clasificación: ✅ VIABLE CON LIMITACIONES

Puede ejecutarse gratuitamente en Windows pero requiere:
- Docker mínimo para SearXNG (no se puede evitar completamente sin alternativa local)
- Instancia de SearXNG para búsqueda web real (o instance pública lenta)
- Playwright + Chromium para contenido JS (opcional fallback)

NO es totalmente sin infraestructura porque necesita algún backend de búsqueda web (SearXNG).

10. RECOMENDACIÓN FINAL
-----------------------------------------

✅ RECOMENDADO como fallback gratuito a Tavily:

Ventajas:
- Código open-source con licencia MIT
- Arquitectura modular bien documentada
- HTTP extractor local evita dependencias externas costosas
- SQLite caché reduce llamadas repetidas
- Gratuito si se usa SearXNG (gratuito)

Desventajas:
- Requiere Docker mínimo para SearXNG (no totalmente localizable sin dependencies)
- Setup inicial más complejo que Tavily puro
- Reader opcional es lento sin Docker o endpoint HTTP

RECOMENDACIÓN PRÁCTICA:
1. Usar Tavily como proveedor principal (rápido, estructura rica)
2. TrailSearch como fallback gratuito cuando Tavily falla por rate limit  
3. SearXNG vía Docker Compose mínimo para backend de búsqueda
4. No activar Reader/Brave inicialmente (slow/expensive)

CONCLUSIÓN: TrailSearch es una alte
na alternativa viable pero no totalmente "sin infraestructura" - necesita al menos Docker mínimo para SearXNG o instancia pública gratuita.

============================================================

Documentación completada sin modificar Research Agent ni instalar dependencias.

---

RESUMEN EJECUTIVO:

✅ TrailSearch ES VIABLE como proveedor de búsqueda gratuito
⚠️ REQUIERE Docker mínimo para SearXNG (no es 100% localizable sin dependencies)  
⚠️ Setup inicial complejo comparado a Tavily directo
✓ Compatible con contrato API actual del Research Agent
✓ Arquitectura bien documentada y modular

DECISIÓN FINAL: NO IMPLEMENTAR INMEDIATAMENTE - REVISAR TRAILSEARCH ANTES CUALQUIER CAMBIO AL PROVEEDOR PRINCIPAL.

Documentos generados en directorio current:
- searxng-evaluation-results.md (evaluación alternativa sin Docker)
- ddgs-evaluation-results.md (hallazgos DuckDuckGo API)
- ddgs-conclusion.md (conclusión final de DuckDuckGo evaluación)  
- trailsearch-audit-report.md (esta auditoría completa)

Lista para aprobación y posible integración futura si se aprueba.
