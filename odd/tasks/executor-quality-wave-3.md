# Executor quality wave 3 (content quality levers)

Tercera ola: las palancas de calidad de *contenido* que quedan después de las olas 1 (high/operativa) y 2 (med/low). Todo vive en `content_generator.py` (+ llm_service/config), por eso un solo writer. La ola 2 dejó: S1 budget skip de proofread (umbral bajo), S4 contexto estático de outline+spec, drafts como texto plano.

## Specs

S1 — Proofread adaptativo (más presupuesto cuando hay margen)
Verbatim (parent, ola 2 cierre): «#3 invertido (proofread adaptativo al revés: más presupuesto cuando hay margen)».
Regla: presupuesto por tiers según el tiempo restante (señal `deadline_at` ya cableada por config.configurable): bajo `EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS` (120, ola 2) → skip con warning (existente); sobre `EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS` (nuevo, default 600) → segunda pasada de pulido de estilo sobre el body ya proofread, misma protección de tokens R-NN (firma) y best-effort (pasada fallida conserva el body anterior + warning). Sin deadline = tier medio (proofread simple, comportamiento ola 2).

S2 — Running glossary real entre secciones
Verbatim (parent, ola 2 cierre): «running glossary real entre secciones (S4 es contexto estático; un glossary incremental requeriría generar secciones en oleadas)».
Regla: las secciones se generan en oleadas de `EXECUTOR_GLOSSARY_WAVE_SIZE` (nuevo, default 4; el pool ya corre concurrency 2, no pierde wall-time); entre oleadas una llamada LLM corta extrae hechos clave de las secciones terminadas (ingredientes, cantidades, nombres propios, promesas) y se inyectan en el prompt de draft de la oleada siguiente. Extracción best-effort: falla o payload unusable → contexto estático de ola 2 S4 (nunca rompe la corrida). Primera oleada = contexto estático. Outline de 1 sección = sin extracciones.

S3 — Structured output real por sección
Verbatim (parent, ola 2 cierre): «structured output real por sección (S9/#12 fue solo validación defensiva)».
Regla: el draft de sección pide `response_format json_object` con `{"body": "..."}` (toggle `EXECUTOR_SECTION_STRUCTURED_OUTPUT`, default True); validación estructural del payload (dict con body string no vacío); payload malformed → `_SectionOutputError` retryeable como transitorio; agotado = error de sección con detalle (misma forma que S3 ola 2). El body validado pasa por el mismo sanitize/proofread de siempre.

## Tasks

- T1 — S1-S3 — worker — content_generator bundle: proofread por tiers, glossary en oleadas, structured output por sección. commit: `9985f9d` (worker `my61noep-d-pg7q`, sin escalations ni continue; RED 19 failed → GREEN 121 focalizados; suite 877/47/1, delta +28 exacto) Risk: item 4 (oleadas cambian el scheduling) → verificación independiente ✅

## Log

L1 (user, verbatim): «Bien quiero que implementes las mejoras de calidad que me nombraste»
L2: Ola 3 autorizada. Feature doc creado (S1-S3 = las tres palancas de calidad nombradas por el parent en el cierre de ola 2). Un solo writer (superficies solapadas en content_generator). Lección ola 2 incorporada: config.py, executor_llm_service.py y test_executor_graph.py entran en la superficie desde el inicio; fields de config aditivos pre-aprobados (EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS=600.0, EXECUTOR_GLOSSARY_WAVE_SIZE=4, EXECUTOR_SECTION_STRUCTURED_OUTPUT=True).
L3: T1 COMPLETA — worker `my61noep-d-pg7q` sin escalations: S1 tiers (rich >=600s → una pasada de pulido con firma R-NN + warnings mergeados; sin deadline = tier medio); S2 oleadas de 4 con extracción JSON entre oleadas (caps 1200/4800 chars por prompt, elements excluidos del glossary — decisión documentada); S3 structured {"body"} con _SectionOutputError retryeable, flag off = path plano; executor_llm_service ya forwardeaba response_format (solo test de forwarding). RED 19 failed/46 passed → GREEN 59/59 content_generator; suite 877/47/1 (delta +28 exacto). Fixture nota: deadline 600s→300s en tests de budget generoso (600 exacto cae en el umbral rich, clock-granular). Revisión parent del diff completo: OK (wave loop con lifecycle por ítem, glossary_box sin extracción post-última-oleada, polish espeja proofread, warnings listas mergeadas). Commit slice T1 (1049 insertions/6 files). Verificación independiente lanzada (Risk item 4).
L4: VERIFICACIÓN INDEPENDIENTE (`my62p1gq-e-vhk0` sobre `9ff9f67`): **PASS sin blockers** en los 6 ítems — S1 (9 probes: orden draft→proofread→polish, borde 599.9/600, firma R-NN, tier por sección), S2 (6 probes: glossary solo entre oleadas, lifecycle por ítem sin resurrección, orden preservado), S3 (11 probes: 7 shapes malformados, flag-off byte-identical), Preservation (warnings list coherente en state/assemble/brief; pins ola 1-2 intactos), Config (3 fields aditivos), Tests (focused 98/98 + probes 29/29; diff aditivo: 0 test functions y 0 aserciones removidas, 20 agregadas). Suite tracked 900/35/12 exit 1: deltas vs 877/47/1 todos ambientales (trafilatura instalado en el venv compartido → +passes; scratch sin .env → 12 store skips pasaron a error). Advisory: umbral rich `>=600` vs «sobre 600» del verbatim — inmaterial (600 exacto es clock-degenerado y el parent+woker sancionaron >=). Scratch del verificador removido. Feature OLA 3 CERRADA.
