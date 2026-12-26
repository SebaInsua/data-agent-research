# Experimentos controlados — área `problems` (2026-12-26)

Feature: `odd/tasks/research-wave-2.md` (T3, Spec S4). Harness: `agent/scripts/problems_area_experiments.py`. Datos crudos: `docs/evaluations/problems_area_experiments_results_2026-12-26.json`.

## Método

Ejecución live contra el stack real (SearXNG `:8081`, adapter SearXNG con params `language=es`/`time_range=year`/`categories=general`, stack de filtros del worker replicado etapa por etapa) sobre las 12 queries del área `problems` del planner (`build_research_plan`, market_validation, market «plantillas de Notion para productividad», geography Argentina): 10 fijas + 2 variaciones.

- **E0** — baseline: las 12 queries tal cual.
- **E1** — factor único: queries sin tokens sociales (`twitter`/`instagram`/`facebook`): 6 queries.
- **E2–E4** — penalty / `excluded_terms` / threshold: ver veredicto por arqueología abajo.

Etapas medidas por query: raw SearXNG → filtro de relevancia del adapter → invalid (url/title) → body < 60 chars → sin dominio → dominio de ruido social → dedup → retenida. Down-ranks (idioma, geo) contados sin drop.

## Resultados

| Variante | Queries | Raw | Post-adapter | Ruido | Dup | Retenidas | Retención | Pase adapter |
|---|---|---|---|---|---|---|---|---|
| E0 | 12 | 220 | 55 | 19 | 2 | 34 | 0.618 | 0.250 |
| E1 | 6 | 100 | 25 | 5 | 0 | 20 | 0.800 | 0.250 |

Por query (E0): las sociales rinden ret 0–6 (media 2.3); las indexables 2–5 (media 3.3). `short_body` 0, `invalid` 0, `no_domain` 0 en las 19 ejecuciones.

## Veredicto por hipótesis (AUDIT_FINDINGS §5)

1. **Dominios no indexables en las consultas — CONFIRMADA (con matiz).** Las 6 queries con token social concentran 14 de los 19 drops por ruido social de E0 y la retención sube de 0.618 (E0) a 0.800 (E1). Matiz: SearXNG no busca dentro de Twitter/Instagram/Facebook — devuelve páginas indexables que matchean el token, así que la queries no rinden cero; rinden **ruido** (perfiles, podcasts, spotify, sociales) que el filtro de ruido del worker descarta tarde.
2. **Penalización severa (hasta −6) — RESUELTA POR ARQUEOLOGÍA.** `calculate_relevance()` con su stack de penalizaciones no existe en `agent/app/`: cayó con el commit `0e0ecf3` (contract-v1). No hay nada que experimentar sin re-introducir código muerto.
3. **`excluded_terms` con términos necesarios — RESUELTA POR ARQUEOLOGÍA.** Mismo destino: el conjunto global no existe en `agent/app/` (grep sin hits; historia git solo `f176a23` → `0e0ecf3`).
4. **Inconsistencia de umbrales 2.5 vs 3.0 — RESUELTA POR ARQUEOLOGÍA.** `minimum_relevance` tampoco existe; el stack vivo es filtro del adapter + etapas del worker medidas aquí.

Tres de las cuatro hipótesis del hallazgo 5 estaban ya resueltas por historia; el benchmark test-01 («área problems, 0 evidencias, INSUFICIENTE») es anterior a ese retiro y a la Ola 1.

## Hallazgos nuevos

- **N1 — el filtro de relevancia del adapter es el matador principal del área**: 25% de pase en ambas variantes (75% de los raw muere antes del worker). Corrobora los advisories R3-001/R3-002 del reporte de auditoría. Candidato de Ola 3 (medición del filtro quoted-phrase sobre queries de pain point).
- **N2 — el threshold de 60 chars no tira nada en vivo**: 0 drops `short_body` en 19 ejecuciones. El gap #3 del reporte (racional del threshold sin documentar) queda con evidencia: nunca dispara en queries ES reales.
- **N3 — la variación EN con segment entre comillas devuelve 0 raw**: `"freelancers y creadores de contenido" problems challenges struggles...` (quoted-phrase EN + segment ES). Nota para Ola 3 (plantilla de variaciones).
- **N4 — el down-rank geo de la Ola 1 dispara en la mayoría de las retenidas** (geo_demoted 1–5 por query) y el de idioma solo en la variación EN, como debe ser: degrada sin dropear.

## Decisión T4 (planner)

**Rutear, no borrar**: strip de los tokens sociales (`twitter`, `instagram`, `facebook`) de las 6 queries del área `problems`, conservando la frase de pain point. Evidencia: el token no aporta indexabilidad (SearXNG no busca dentro de las plataformas) y sí atrae ruido; la frase de dolor sí rinde ( las queries de foro y pain-point puras son las de mayor retención de E0/E1).