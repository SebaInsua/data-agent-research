# Wave 5 live verification — 3 research runs (2026-12-26)

Three `/research/run` market_validation runs with the **LLM planner on** (`RESEARCH_PLANNER_LLM=on`,
Strata `:8080`, model `qwen4-35b-a3b-custom-qwen4-35b-a3b-uncensored-q4-k-m`), all completed with
0 errors. Raw responses: `wave5_live_3runs/wave5-r{1,2,3}.json`.

| Run | Market | Segment | Geography | Time | Evidence (D/C/P) | Scores D/C/P/V | Candidates |
|---|---|---|---|---|---|---|---|
| r1 | plantillas de Notion para productividad | freelancers y creadores | Argentina | 83s | 58 (36/11/11) | 6.1 / 5.0 / 5.0 / **7.8** | 21 |
| r2 | hojas de calculo y facturas para oficios | electricistas y plomeros | México | 82s | 40 (16/12/12) | 5.5 / 5.6 / 5.0 / **0.0** | 0 |
| r3 | planes de meal prep para gente que va al gimnasio | cocinantes urbanos | España | 88s | 39 (16/12/11) | 5.5 / 5.0 / 5.0 / **0.0** | 0 |

## 1. LLM planner quality (the D12 bet)

Queries are genuinely market- and geography-aware in all three runs — no boilerplate, no social
tokens:

- **r1 (AR)**: «cuánto cuesta una plantilla de notion en argentina», «dónde comprar plantillas de
  notion en argentina con mercado pago», «cómo facturar… con monotributo».
- **r2 (MX)**: «apps de cotizaciones y facturación para plomeros y electricistas México»,
  «CONTPAQi Facturación» (real Mexican invoicing software), «cómo saber cuánto cobrar por mano de
  obra si soy electricista independiente».
- **r3 (ES)**: «meal prep a domicilio Madrid precio menú semanal», «menuditas meal prep opiniones
  y precios» (real Spanish meal-prep services), «cuánta gente hace meal prep en España tendencias».

Domains follow the market: r1 → notion.com (12) + gumroad creator shops; r2 → Mexican-local
(presupix.com, tarifareal.com, tienda.arq.com.mx, operlio.io/mexico); r3 → Spanish (makroa.com,
elpais.com).

## 2. Sellability is a Gumroad monoculture

- r1: 21 Gumroad candidates → sellability 7.8, saturation "high".
- r2/r3: Gumroad discovery returned **0 products** (`gumroad_no_products`) → honest
  "source unavailable" evidence (D5 wave-2 behavior working as designed) → 0 candidates →
  sellability 0.0, `demand_signals: None`, `brief.sellability: null`.

Two problems on the r1 side:

1. **Discovery noise**: the first candidate is *"Aprende VFX Level Up Your CGI"* ($37, 0 reviews) —
   a VFX course in a Notion-templates market. Keyword discovery matches loosely; there is no
   relevance gate between `title_stem` and the market. Saturation reads "high" on noisy supply.
2. **Zero-review signals**: `demand_signals` are derived from candidates with 0 reviews and
   `sales_count: unavailable` (provenance honestly tagged `real`/`unavailable`, but weak).

**Wave-6 candidate**: an English market anchor for commercial connectors only (Gumroad has almost
no ES supply) — constrained to the commercial area, not the SearXNG ghost that produced 137551c9;
plus a title↔market relevance gate before candidates enter scoring.

## 3. Geographic coverage is still weak

`geographic_ratio`: r1 0/36 demand, r2 3/12 competition, r3 1/16 demand. The wave-1 fix computes
the ratio structurally, but SearXNG's geo signal is sparse for ES-language queries — the metric is
honest but mostly zero. Not a regression; a known ceiling of the current search layer.

## 4. Operational notes

- **CP1252 ñ gotcha (again)**: `wave5-r3` first returned HTTP 400 "There was an error parsing the
  body" — Git Bash passed `españolas` as CP1252 bytes. Fix: payload written UTF-8 by python,
  `curl --data-binary @file`. Recorded in the wave-5 feature doc residuals.
- `report` is a 14-key dict; the plan lives in graph state, not the response — verify planner mode
  via direct script or the agent log, not the API body.
- Evidence without hostname = connector rows (google_trends 3, gumroad-unavailable 3 per ES run).

## Verdict

The LLM planner holds up across three markets: queries are localized, pain-point phrased, within
caps, and zero errors/fallbacks in 3/3 runs. The weak seam moved downstream: **commercial
evidence (Gumroad-only) and geographic signal**, not query generation. Next candidates: EN anchor
for commercial connectors + candidate relevance gate (wave 6), geographic coverage (search layer).