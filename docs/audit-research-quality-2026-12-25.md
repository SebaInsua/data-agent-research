# Auditoría de calidad del Research — 2026-12-25

**Objetivo**: auditoría completa del proyecto centrada en las debilidades del subsistema de research, para darle mejor información al agente ejecutor usando únicamente meios gratuitos (S1–S3 de `odd/tasks/research-quality-audit.md`).

**Metodología**: tres exploraciones read-only delegadas con evidencia `path:line` — (A) pipeline de research (grafo, nodos, scoring, brief del ejecutor), (B) capa de datos/búsqueda (conectores, adapter SearXNG, enriquecimiento), (C) evidencia previa (AUDIT_FINDINGS.md, docs/evaluations, fallos reales documentados). Spot-checks del parent confirmaron las dos premisas más fuertes: el comentario del planner que documenta la decisión de no-wiring del LLM, y los params del adapter (`trailsearch_adapter.py:204`).

---

## 0. Hallazgo estructural: el research NO tiene ningún LLM

El pipeline de research es **100% determinista de punta a punta**: planner → worker(s) → aggregate → evaluate → report. `planner.py:9-12` documenta que `llm_service` se conectó a propósito solo para queries y quedó **desconectado** (llamadas bloqueantes de hasta 120s contra Ollama remoto). Las queries salen de plantillas templateadas (`NICHE_CATALOG`, market-agnostic) y el scoring es aritmética pura.

Esto es importante porque la causa raíz del peor fallo real documentado (job `137551c9`: brief de gastronomía → 13 candidates marketplace en catalán/italiano, findings de DeFi/hoteles) es exactamente esto: **un catálogo de nichos que no conoce la semántica del pedido**. Y la restricción que lo justificaba (Ollama bloqueante) **ya no existe**: hay Strata local en `:8080` sirviendo Qwen4-35B, OpenAI-compatible y gratuito. La limitación "research sin LLM" fue una decisión de infraestructura de dic-2026, hoy obsoleta.

---

## 1. Debilidades priorizadas por impacto en lo que recibe el ejecutor

### D1 — El brief del ejecutor se construye sobre el top candidate GLOBAL sin filtrar 🔴
- El filtro de relevancia (`candidate_is_relevant`) solo se aplica dentro de `_build_niche_ranking` (`report.py:126-130`), nunca a `report["candidates"]` → el concepto del ejecutor puede ser un item marketplace catalán/italiano ajeno al nicho. **Causa raíz mecánica de 137551c9.**
- Además, en `niche_discovery` el brief **ignora `niche_ranking` completo**: el ejecutor nunca ve los nichos rankeados (`executor_brief.py:201-247`).
- Se pierde entre report y brief: findings, scores, evidence URLs, geography, economics/feasibility del top candidate.
- **Fix gratuito**: (1) aplicar `relevance_terms(market, segment, objective)` a los candidates del brief; (2) cuando `research_type == "niche_discovery"`, seed del concept desde el entry rank-1 de `niche_ranking` (niche, suggested_product, banda de precio de su evidencia atribuida).

### D2 — Cero filtros de idioma/geo en los resultados de búsqueda 🔴
- El adapter manda solo `{"q": query, "format": "json"}` (`trailsearch_adapter.py:204`): SearXNG acepta `language`, `time_range`, `categories`, `engines` y **no se usan nunca**.
- `geo_relevance` es regex de mención de palabra entera en título+snippet (`worker.py:92-99`) — un snippet que menciona "Argentina" cuenta; no hay chequeo de dominio/moneda ni filtrado.
- El worker no tiene filtro de idioma pese a existir `state["language"]` → snippets catalanes/italianos pasan el filtro de 60 chars.
- Rutas de contaminación mapeadas: variaciones EN del planner (`planner.py:145-163`), HN corpus EN-only, Trends `hl="es"` + `geo=""` (datos mundiales), Gumroad `Accept-Language: es-AR` hardcodeado, engines SearXNG sin locale.
- **Fix gratuito**: params `language`/`time_range`/`engines`/`categories` en el adapter; filtro determinista de idioma en el worker (stopwords/tokens compartidos con el vocabulario del `language`, o down-rank de confianza); geo como filtro o peso de scoring, no solo tag.

### D3 — La tuning de SearXNG vive dentro del contenedor, no en el repo 🔴
- `searxng-compose.yml` no monta settings.yml; el tuning vivo (wikipedia/mojito deshabilitados tras el probe P8) se **pierde en cualquier `docker compose up` de recreación** (RUNBOOK:40-52). Defecto ambiental recurrente ya cobrado dos veces (P8, 764fc35d).
- **Fix gratuito**: settings.yml versionado en el repo (`use_default_settings: true` + tweaks de engines) montado por compose.

### D4 — Tres claves de dedup distintas en tres capas 🟠
- Adapter: URL lowercase completa (`trailsearch_adapter.py:97`); worker: strip de query string (`worker.py:144-146`); grafo `merge_evidence`: solo quita `#fragment`, conserva query (`state.py:7-19`). La misma página sobrevive como duplicada.
- **Fix gratuito**: una sola función de clave compartida (normalizada con query stripped).

### D5 — Scoring = cobertura de evidencia, no demanda comercial 🟠
- Area score = `count*0.5 + domains*0.5` y `confidence*7 + geo_ratio*3` (`evaluator.py:222-260`); el propio report lo admite en sus limitations.
- **Sellability colapsa a 0 fuera de Gumroad**: `PLATFORM_FEES` solo tiene Gumroad (`candidate_scoring.py:78-80`) → cualquier candidate priceado en Etsy/Hotmart/Kiwify/Payhip recibe margin_factor 0.0.
- `demand_signals` del brief se marcan `"real"` para cualquier lista no vacía (`executor_brief.py:240`) siendo snippets sin números — contradice la regla de honestidad de candidate_scoring.
- **Fix gratuito**: constantes de fees públicas (documentadas) para Etsy/Hotmart/Kiwify/Payhip; provenance `"derived"` para señales snippet-based.

### D6 — Queries desperdiciadas y el área `problems` muerta 🟠
- El planner genera queries a Twitter/Instagram/Facebook (`planner.py:198-207`) y el worker **descarta esos dominios como ruido** (`worker.py:47-51`) → queries garantizadas desperdiciadas.
- Los 4 hipotéticos del hallazgo 5 de AUDIT_FINDINGS sobre el área `problems` **nunca se experimentaron** (penalty de relevancia hasta −6, `excluded_terms` que contiene los términos necesarios, inconsistencia de threshold 2.5 vs 3.0). corroboración independiente: benchmark test-01 → área problems con 0 evidencias, veredicto "INSUFICIENTE".
- **Fix gratuito**: quitar/rutear las queries sociales; correr los 4 experimentos controlados del hallazgo 5 (ya especificados en la recomendación 6.3 de AUDIT_FINDINGS).

### D7 — Conectores con límites diminutos y params ignorados 🟡
- Trends recibe la geografía y manda `geo=""` (`trends.py:101`) → interés worldwide, no local.
- HN: 5 hits, 2 queries, sin filtro de recencia (soporta `numericFilters=created_at_i>` gratis); español → 0 hits frecuentes.
- Reddit: existe y es gratis (100 req/min) pero **apagado por default** (creds opt-in).
- Wikipedia pageviews: 2 títulos, stopwords-stripped, proxy débil, 404 frecuentes.
- **Fix gratuito**: pasar geo ISO-3166 a Trends; subir límites + recencia en HN; documentar/encender Reddit; ampliar Wikipedia.

### D8 — Enriquecimiento de páginas superficial 🟡
- Solo 17 dominios marketplace califica (`page_enrichment.py:53`), ≤8 URLs, requests+bs4 sin JS, solo emite si hay campos numéricos.
- **Fix gratuito**: extender full-text extraction a los top-N de evidencia no-marketplace por score.

### D9 — `commercial_extraction` solo entiende EN/ES 🟡
- Patrones de ventas/resñas EN/ES únicamente (`commercial_extraction.py:41-44`); sin catalán/italiano/portugués/francés, faltan TLDs .es/.it/.ca → los items contaminados tampoco aportan data comercial.
- **Fix gratuito**: regex adicionales + dominios.

### D10 — Sin cap de evidencia 🟡
- Evidence ilimitado (max 10/query pero sin truncación posterior) → ruido en report y candidates para mercados amplios.
- **Fix gratuito**: cap determinista por área antes de scoring (por search_score/confidence).

### D11 — Código muerto y docs stale 🟢
- `connector_registry.py` + `connector_base.py` + `hotmart_mock.py`: mock puro detrás de `use_commercial_connectors`, que nada en `app/` activa nunca.
- Docs stale: `docs/ai-context/research/AUDIT_STATUS.md`, `RESEARCH_WORKFLOW_BASELINE.md` (threshold 100→60, "no ventas"→`has_sales_data`); threshold del worker deriva 100→75→60 sin decisión documentada (FASE_1 dejó la decisión abierta).
- **Fix gratuito**: retire + sync de docs.

### D12 — (Estratégico) Research sin LLM con LLM local disponible 🔵
- La decisión de desconectar el LLM del planner (Ollama bloqueante) es de dic-2026; hoy Strata sirve Qwen4-35B local y gratis en `:8080`.
- Un planner con LLM generaría queries y catálogo de nichos **conociendo market/segment/objective** — ataca la causa raíz de D1/137551c9 desde el origen, no solo el filtro.
- Riesgos a controlar: latencia (ya hay timeout 600s configurado en el ejecutor; el planner haría 1-3 llamadas), validación de output (schema Pydantic + fallback al catálogo determinista si falla), y que el modelo no divague (prompt acotado + catálogo como prior).
- **Fix gratuito**: wiring del planner a Strata con fallback determinista. Es una decisión de producto, no solo un fix.

---

## 2. Plan de mejoras gratuitas (olas)

| Ola | Items | Esfuerzo | Impacto esperado |
|---|---|---|---|
| **1 — Entrada limpia** | D2 (params SearXNG + filtro idioma + geo), D3 (settings.yml en repo), D4 (dedup unificada), D1 (brief filtrado + seed desde niche_ranking) | Chico-mediano | Ataca directamente la contaminación y el concept equivocado del ejecutor |
| **2 — Scoring honesto** | D5 (fees multi-marketplace, provenance derived), D6 (queries sociales + experimentos hallazgo 5) | Chico + experimentos | Sellability deja de colapsar a 0; área problems revive o se entierra con evidencia |
| **3 — Fuentes y extracción** | D7 (Trends geo, HN recencia/límites, Reddit on), D8 (enrichment amplio), D9 (patrones CA/IT/PT), D10 (cap evidencia) | Mediano | Más y mejor evidencia por query |
| **4 — Higiene** | D11 (dead code + docs) | Chico | Reducción de superficie de confusión |
| **5 — Decisión estratégica** | D12 (planner con LLM local Strata + fallback) | Mediano | Research pasa de templates market-agnostic a queries con semántica del pedido |

Orden recomendado: ** Ola 1 → verificación live (job real + geographic_ratio > 0) → Ola 2 → experimentos D6 → Ola 3 → D12 como decisión explícita**.

## 3. Qué NO repetir (ya intentado y cerrado)

- Research-quality (2026-12-19): parsing JSON SearXNG, retry-on-empty, **fix del bug geo (worker emitía `"in {geography}"` vs evaluator `"target_market"` → geographic_ratio SIEMPRE 0)**, dedup por contenido, confidence fine-grained.
- Research-pipeline-quality: catálogo condicionado por archetypes deterministas, filtro de relevancia pre-ranking, provenance `null` vs `0.0`, query Gumroad first-entry. Debilidades conocidas del filtro: R2-001 (una palabra compartida pasa), R3-001 (puede tirar candidates válidos sin fallback).
- SearXNG-evidence-quality: filtro de relevancia en el adapter (keys on FIRST quoted phrase — advisory R3-001/R3-002), engines muertos deshabilitados en contenedor.
- Dead ends medidos: **Etsy 403+captcha** (excluido), **Hotmart keyword search no existe** (Fase 2 descartada), B7 multi-marketplace inviable, `engines=` probe fue red herring (brave ya estaba off por default).
- Repo-hygiene: dead code removido (incl. bug latente `"nfd"`), dedup del adapter limpiado.

## 4. Gaps que nadie midió

1. Experimentos causales del área `problems` (hallazgo 5) — el gap de mayor valor conocido.
2. Re-evaluación con providers reales del set de métricas 2026-12-04; error cases (timeouts/empty) sin testear.
3. Threshold de 60 chars del worker sin racional documentado (ejemplos reales nunca revisados).
4. `geographic_ratio` nunca confirmado > 0 en un run live post-fix.
5. Calidad del report/brief **como la consume `executor_brief.py`** — cero evidencia previa.
6. Los 4 archivos de resultado raíz (`audit_metrics_real_results.txt`, `eval_output.txt`, `real_research_after_fixes.txt`, `real_research_diagnosis.txt`) nunca analizados; backend/frontend sin auditar.
7. Efectividad del validation loop (R7/B6) nunca medida.
8. Benchmarks: solo existe Prueba 01; la comparación Qwen4-35B está pendiente (ahora con el uncensored corriendo, es el momento).

---

*Audit read-only: no se cambió código. Generado por el parent (el Gentleman) a partir de handoffs de tres `gentle-ai-explore`. Feature doc: `odd/tasks/research-quality-audit.md`.*