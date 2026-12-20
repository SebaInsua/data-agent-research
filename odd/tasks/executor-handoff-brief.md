# Feature: executor-handoff-brief (Fase 4 / R2)

Brief estructurado que data agent entrega al **agente ejecutor** para construir el producto digital investigado. Es el eslabón que falta del flujo del usuario: research → ejecutor → publicación/marketing.

## Specs
- **S1**: `build_executor_brief(report)` deriva un brief del report de research (candidates rankeados + evidence + market/target_segment/objective). Los campos **medidos** (`price_band`, `competition`, `demand_signals`) se marcan con procedencia (`real` / `derived` / `unavailable`); **nunca se inventan números**.
- **S2**: Los campos **advisory** (`differentiation`, `mvp_scope`, `success_criteria`) se marcan explícitamente como recomendaciones derivadas de los datos medidos, no como datos medidos.
- **S3**: `render_brief_markdown(brief)` renderiza el brief en markdown legible para el agente ejecutor.
- **S4**: El brief se integra en el report final (`report["executor_brief"]`, aditivo) y se agrega el campo `executor_brief` al schema `ResearchReport` (default `None`, aditivo). **No** se crea un state key nuevo (evita el gotcha de LangGraph que descarta keys no declaradas).
- **S5**: Si no hay candidatos ni evidencia comercial, el brief se marca con procedencia `unavailable`/degradada y advisory claro; nunca fabrica datos.

## Datos reales disponibles para derivar (medidos)
- `candidates`: `marketplace`, `title_stem`, `price`, `currency`, `sellability`, `reviews_count`, `sales_count`, `evidence_urls`.
- `evidence`: incluye Gumroad (`source_metadata.product.price`, `marketplace_total`, `ratings`) y marcadores de demanda (`source_type="demand_signal"`).

## Tasks
- T1 | S1, S2, S5 | executor-brief | done | `agent/app/services/research/executor_brief.py`: `build_executor_brief(report)` + `render_brief_markdown(brief)`. Procedencia real/derived/unavailable en campos medidos; advisory marcado.
- T2 | S1–S3 | tests | done | 8 tests TDD (RED→GREEN) en `test_executor_brief.py`: price band real (Gumroad), competition, demand signals, advisory marcado, sin-candidatos → unavailable, markdown render.
- T3 | S4 | wiring | done | `report.py` agrega `report["executor_brief"]` (aditivo, sin state key nuevo) + campo `executor_brief` aditivo en `ResearchReport`. Suite agent **262 passed / 34 skipped / 0 failed**.

## Log
- **L1**: Autorizado 2026-12-20 (usuario eligió "Saltar Hotmart → Fase 4 (brief ejecutor)"). Hotmart gratis descartado por débil (sin precio/saturación/keyword medido en vivo). El flujo research→ejecutor necesita un handoff artifact estructurado.
- **L2 (2026-12-20)**: Fase 4 CLOSED — commit `2d92a94` (5 archivos). `executor_brief.py` deriva el brief del report: campos **medidos** (`price_band`, `competition`, `demand_signals`) con procedencia `real`/`derived`/`unavailable` (nunca inventan números); campos **advisory** (`differentiation`, `mvp_scope`, `success_criteria`) marcados explícitamente como recomendaciones. Wiring aditivo en `report.py` (sin state key nuevo) + campo `executor_brief` en `ResearchReport`. Suite agent 254→**262 passed / 34 skipped / 0 failed**. S1–S5 cubiertos.