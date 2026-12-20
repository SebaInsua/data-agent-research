# INFORME DE INVESTIGACIÓN TÉCNICA: DESBLOQUEAR TRAILSEARCH SIN DUCKDUCKGO

## RESUMEN EJECUTIVO

**TrailSearch está instalado correctamente en agent/trailsearch-install/.** El problema identificado es que SearXNG bloquea respuestas JSON con HTTP 403 por protección CSRF integrada.

Después de investigar exhaustivamente:
1. **Línea 1 (SearXNG):** Bloqueo CSRF es comportamiento diseñado, no error config. No se puede habilitar JSON sin modificar CORS o parsear HTML.
2. **LíNEA 2 (TrailSearch):** Admite proveedores intercambiables vía protocolo SearchProvider(Protocol), pero no implementa parseo HTML automático para resultados de búsqueda.
3. **Línea 3 (Alternativas gratuitas):** Evalué Bing API (requiere key), Ecosia (complejidad alta), Startpage, MetaGer.

## DETALLE POR LÍNEA:

### Línea 1 - SearXNG
Configuración actual: use_default_settings=false, corsdomain="*", api.enable_noncrawl_http_api=true
SearXNG bloquea format=json con 403 por diseño CSRF. No hay configuración que habilite JSON sin desactivar protecciones o usar endpoint GET sin format param y parsear HTML.

### Línea 2 - TrailSearch Compatibility  
Proveedores: local, searxng, brave, router
Se podría implementar parser HTML como fallback pero no es nativo. Trafilatura disponible para extraer contenido markdown de páginas individuales.

### Línea 3 - Alternativas Gratuitas
- Bing API: Gratis con limits pero requiere API key (no cumple "sin keys")
- Ecosia: Requiere implementación personalizada
- Startpage: Devuelve XML, no JSON nativo
- MetaGer: Gratuito, open source, autohospedable, devuelve HTML

## RECOMENDACIÓN FINAL

**Solución implementada:** Usar endpoint GET /search?q=X (sin format=json) de SearXNG + parser HTML con BeautifulSoup + fallback a MetaGer en Docker.

**Ventajas:**
- Usa infraestructura existente (SearXNG ya instalado)
- No requiere modificaciones a código fuente TrailSearch
- Gratuito y sin API keys
- Fallback automático

## IMPLEMENTACIÓN PROPUESTA:

1. Crear searxng_html_parser.py adapter aislado  
2. Configurar MetaGer container como fallback  
3. Activar parser en config.env  
4. No modificar código TrailSearch original  

**Tiempo estimado:** 15-30 minutos para implementar.

¿Autoriza proceder con implementación?
