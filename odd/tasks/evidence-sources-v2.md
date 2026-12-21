# evidence-sources-v2 — Fuentes de evidencia gratuitas más allá de SearXNG

Objetivo: llevar la calidad de evidencia web al techo gratis sin APIs de pago. Contexto duro: `google cse` (engine de SearXNG) muere el 2027-01-01 (Custom Search JSON API cerrada); Gumroad queda descartado como fuente (ToS prohíben scraping, enforce 2027-01-14); Brave free tier terminado (tarjeta obligatoria).

## Specs

S1: Probe de Tavily, Jina Reader, Kwinside y Exa contra queries reales de Gastronomia, comparando calidad contra el estado actual (snippets de SearXNG). Criterio verbatim del usuario: «gratis, sin tarjeta, medible».
S2: Integrar el engine ganador de búsqueda detrás de flag opt-in con presupuesto de consultas; SearXNG+bing queda como colchón. Sin cambiar el comportamiento default.
S3: Señales de demanda: fix de tendencias (pytrends está archived y devuelve 400 en este entorno) con trendspy o datos públicos de Google Trends en BigQuery; volumen de keywords con Kwinside.
S4: Escuchas sociales: Reddit API (OAuth gratis, requiere aprobación) y HN Algolia API (gratis, sin key).

## Tasks

- T1 (S1): probe de fuentes nuevas vs estado actual. **Jina Reader DONE**: 12/12 éxito sin key. Tavily 2/2 OK (relevancia alta, ~0.9s, snippets ~1300 chars); Exa 2/2 OK (semántico, ~0.8s); **Kwinside descartado por ahora** (auth OK pero backend caído: "Keyword data temporarily unavailable" incluso con kw=apple gratis; ejemplo SERP de su homepage da Server Error). Los probes son scripts temporales, sin commit.
- T2 (S2): integrar engine ganador detrás de flag + presupuesto de consultas en el adapter. **DONE**: Tavily (principal) + Exa (semántico) en `web_search_providers.py`; flags opt-in `RESEARCH_USE_TAVILY`/`RESEARCH_USE_EXA` (default off = comportamiento intacto); `SearchBudget` mensual persistido en `agent/data/search_budget.json` (default 900/mes por provider); SearXNG+bing colchón; 14 tests nuevos, suite 398 passed exit 0. commit: a5d0583
- T3 (S3): fix de tendencias + volumen de keywords. commit: pendiente
- T4 (S4): Reddit + HN listening. commit: pendiente

## Log

L1 (2026-12-21, usuario): «Okey bueno entonces gumroad queda descartado de momento, cual es la recomendacion final de implementacion?» → tras la recomendación, eligió «Sí, arrancar el probe ya».
L2 (2026-12-21, asistente): Gumroad descartado (conector queda en código, no se usa como fuente de evidencia). google cse muere 2027-01-01 → urgencia de reemplazo. Brave free tier muerto (feb-2026, tarjeta obligatoria). Fase 0 aprobada: probe antes de cualquier integración.
L3 (2026-12-21, probe Jina Reader sin key): 12/12 URLs exitosas; texto medio 70.566 chars vs snippets de ~150 chars; overlap de términos del subject **3.0/6 en texto completo vs 1.5/6 en snippets**; latencia media 6.5s. Conclusión: Jina es un enricher viable y gratis — el filtro de relevancia pasa de casi ciego (snippet 150 chars) a informado. Caveat: cap de longitud antes de almacenar (SlidesCarnival devolvió 434k chars). Tavily/Exa/Kwinside ya tienen keys del usuario.
L4 (2026-12-21, probe Tavily/Exa/Kwinline con keys del usuario): **Tavily** 2/2 queries OK, ~0.9s, 5 resultados, snippets ~1300 chars; relevancia ALTA en query 1 ("Guía Plantilla Presupuesto Cocinero 2026" — evidencia exacta de producto digital) y relevante en query 2 (plantillas de libros de recetas, Wix). **Exa** 2/2 OK, ~0.8s, texto 1500 chars; query 1 tipo chef-a-domicilio (ruido similar a SearXNG), query 2 MUY dirigida semánticamente (carrusel de recetas TikTok, kit de recetas). **Kwinside** descartado por ahora: auth funciona (créditos se descuentan; param correcto es kw+se+key, NO seed) pero backend caído — "Keyword data is temporarily unavailable" incluso con kw=apple, y el ejemplo SERP de su homepage devuelve Server Error. Reintentar más tarde; el volumen de keywords de T3 necesita fuente alternativa. Claves usadas solo vía env vars, nunca commiteadas.
L5 (2026-12-21, T2 implementada): commit a5d0583 en rama feat/evidence-sources-v2 (apilada sobre feat/research-pipeline-quality). Slice boundary: este commit es la unidad T2 (545 inserciones con tests+doc); el diff acumulado vs main (~34k líneas, 84 commits) incluye features previas — la forma de entrega (PR apilado o squash) se decide al publicar. Assess nativo: risk medium, reviewDue false (under_budget), verifier independiente no requerido.