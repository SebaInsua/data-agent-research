# Product visual quality + media bundle (ZIP)

Improve the visual quality of generated products (PDF) and deliver them as a ZIP
bundle with stock images and printable bonuses. Video is deferred.

Status: **implemented and verified** — base feature live-verified end-to-end (real Pixabay fetch on a real approved artifact) + extension **S5** (frontend preview of every bundle file + ZIP button) implemented (T8 `f745c39`, T9 `0ed9177`; backend 532 passed, frontend build+lint green). Branch `feat/product-visual-media`.

## Approach (settled)

- **Delivery format: ZIP** with several files (`producto.pdf` + `videos/` + `imagenes/` + `README.txt`), not a single PDF.
- **Images: stock (Pexels / Pixabay)** — free, commercial-safe (no mandatory attribution), professional quality, **no GPU contention**. The executor decides which sections need an image (+ a search query) → «según necesite el producto».
- **Printable bonuses**: planners, checklists, recipe/workout cards via reportlab (free, high perceived value — the classic digital-product bonus).
- **Video: deferred**, or only where it clearly helps (e.g. exercise technique demos). See honest constraints below.

## Specs

- **S1** — User: «mejorar la calidad visual del producto y complementarlo con videos o imagenes segun necesite el producto» … «de forma gratuita manteniendo buena calidad» … «Necesito honestidad de tu parte.»
- **S2** — User: «seguro a la hora de entrega un producto de entrega un zip con varios archivos, es decir podemos entregar el pdf y ademas videos explicativos etc».
- **S3** — User confirmed the approach: «Sí: PDF + bonuses + imágenes» (video después).
- **S4** — Image source: «Vamos con la recomendación que vos digas» → **stock (Pexels/Pixabay)**.
- **S5** — User: «Bien, necesito tambien que agregues una vista previa en el front de todos los archivos que se generan, porque en este momento no estaria pudiendo ver nada de lo que se genero, la idea es que haya una vista previa y un boton para descargar el zip, yo digo zip pero por lo general los productos digitales se venden en ese formato ?» → ZIP confirmed as the standard delivery format (Gumroad/Hotmart/Etsy ship multi-file products as ZIP); the frontend must preview **every** bundle file (PDF, images, bonuses, README) alongside the ZIP download button.

## Honest constraints & decisions (do not re-litigate without new evidence)

- **No AI video for commercial products.** Free tiers are watermarked + tightly limited (Runway ~125 credits/mo, ~5s clips; Sora-via-Bing 5s 480p). Rejected as not commercial-grade.
- **AI local images (Stable Diffusion / Flux) rejected for Phase 1.** The GPU is **shared with the executor LLM** (qwen4-35b) → contention; plus setup and inconsistent quality. Stock is the reliable free path.
- **Stock licensing.** Pexels/Pixabay allow commercial use **without mandatory attribution**. Needs a free API key (store as env var, never commit).
- **reportlab is the current renderer** (`backend/app/services/product_builder.py`, `reportlab==5.2.0`, pure-Python, **no system deps** — WeasyPrint was deliberately avoided). Images embed via the `Image` flowable. Keep "no system deps" unless a step truly needs one.
- **ZIP** via Python stdlib `zipfile` (free, no deps).
- **Generated video (slideshow + narration)** would need ffmpeg (system binary) or moviepy/opencv (dep) → only if the user later prioritizes it; quality is "narrated slideshow", not produced video.
- **The agent does NOT generate the PDF.** It produces a JSON artifact (spec + sections); the **backend** renders the PDF. Image/bonus/ZIP work lands mostly in the backend + the executor planner.

## Tasks (proposed, incremental — implementation NOT yet authorized)

- **T1** (S1, S4) — *Media plan in the executor*: planner emits, per section, an image need + search query, and which bonuses fit the product. Route: **agent**. Commit: `7f3e5d3`
- **T2** (S1, S4) — *Stock image fetching service* (Pexels/Pixabay API, free key) + local caching. Route: **backend or agent service**. Commit: `401abf2` + Pixabay fallback provider (same branch, see `## Log` L6/L7).
- **T3** (S1) — *Embed stock images in the PDF* (`product_builder.py`, `Image` flowable). Route: **backend**. **Highest value, most reliable → do first.** Commit: `c1c6df1`
- **T4** (S3) — *Printable bonuses* (planners / checklists / cards) via reportlab. Route: **backend**. Commit: `e7f0390`
- **T5** (S2) — *ZIP packaging* (stdlib `zipfile`) + download route serving the bundle. Route: **backend**. Commit: `cc6d7f7`
- **T6** (S2) — *Frontend*: download the ZIP. Route: **frontend**. Commit: `58c4dc2`
- **T7** (S2) — *Video (deferred)*: only if prioritized later; stock B-roll or narrated slideshow (ffmpeg dep). Route: **backend**. Commit: —
- **T8** (S5) — *Bundle preview endpoints*: `GET /executor-jobs/{job_id}/product-bundle-files` (manifest: path/kind/size per member) + `GET /executor-jobs/{job_id}/product-bundle-file?path=` (inline bytes; exact member lookup, no traversal). Route: **backend**. Commit: `f745c39`
- **T9** (S5) — *Frontend preview*: «Producto»/«Paquete» tabs in the split view; per-file preview (PDF iframe, image, README text) + the existing ZIP download button. Route: **frontend**. Commit: `0ed9177`

**Incremental order:** T3 (images in PDF) → T4 (bonuses) → T5/T6 (ZIP + download) → T7 (video later). T1/T2 support T3.

## Where things live (grounding)

- PDF rendering: `backend/app/services/product_builder.py` (reportlab; cover, TOC, sections, ficha).
- Product artifact: `agent/app/nodes/executor/assemble_product.py` (JSON: spec + sections; recipe renumbering).
- Executor graph: `brief_loader → product_planner → content_generator → assemble_product`.
- Download route: `backend/app/api/routes/executor_jobs.py` (`.pdf` content-disposition at ~:173).
- Frontend PDF viewer/download: `frontend/src/components/ProductSplitView.tsx`.
- Executor config: `agent/app/core/config.py` (LLM base URL/model, concurrency; `EXECUTOR_PROOFREAD_ENABLED`).

## Resolved decisions (implementation session)

- Media plan lives in **`product_planner`** (extends `spec` with `media_plan` + `bonus_plan`); no new node.
- Provider: **Pexels preferred, Pixabay fallback** — keys via env vars `PEXELS_API_KEY` / `PIXABAY_API_KEY` (never committed; Pexels paused new-key issuance around Sep 2026, see L6). Graceful degradation: no key / fetch error → product builds without images.
- Images are **embedded in the PDF AND shipped as separate files** in `imagenes/`.
- Bonus types v1: **`weekly_planner`** + **`checklist`** (derived only from real artifact content, no fabrication); `recipe_card` deferred.
- ZIP structure: `producto.pdf`, `imagenes/<slug>.jpg`, `bonuses/<type>.pdf`, `README.txt`; route `GET /executor-jobs/{job_id}/product-bundle` (application/zip).
- QA: the `qa3` scripts do **not exist** in the repo (explorer verified); a minimal curl-style QA will be recreated at close.

## Slice boundaries (work-unit commits on feat/product-visual-media)

- `401abf2` T2 stock_images service + tests · `c1c6df1` T3 PDF embedding + tests · `e7f0390` T4 bonuses + tests · `cc6d7f7` T5 bundle + route + tests · `58c4dc2` T6 frontend ZIP download · `7f3e5d3` T1 agent media/bonus plan (config.py normalizado a LF en este commit; el resto sin commit de sesiones previas — PROOFREAD flag y test de warnings — queda intacto en el worktree). Backend slice total ≈ 1300 authored lines split into 4 behavior slices; full backend suite (517 passed) and agent suite (471 passed, 35 skipped) verified. Extension S5: `f745c39` T8 preview endpoints + 9 tests · `0ed9177` T9 frontend preview tabs (backend 532 passed, frontend build+lint green).

## Log

- **L1** (user, verbatim): «Bien ahora que la calidad del contenido del producto esta correcta necesito mejorar la calidad visual del producto y complementarlo con videos o imagenes segun necesite el producto. Busques cual seria la manera de implementarlo de forma gratuita manteniendo buena calidad. Necesito honestidad de tu parte.»
- **L2** (user): «cuando te dije que queria agregar videos me refiero a que seguro a la hora de entrega un producto de entrega un zip con varios archivos, es decir podemos entregar el pdf y ademas videos explicativos etc».
- **L3** (user): «Todavia no lo se, segun los tipicos ejemplos de productos digitales vos que me recomendas?» → recommendation given: printable bonuses + stock images are the high-value free core; video deferred (generic B-roll lowers perceived value in an ebook).
- **L4** (user): «Sí: PDF + bonuses + imágenes» (approach confirmed; video later).
- **L5** (user): «Guarda la feature completa detallada en un md asi abro sesion nueva y lo arranco ahi» → this doc written; **implementation NOT authorized in this session**.
- **L6** (user, verbatim): «New API key issuance is currently paused and cannot be requested. esto dice en la pagina de pexels» → confirmed by sources: Pexels paused new API key issuance (~Sep 2026, no reopening date; existing keys frozen at 200 req/h). Pixabay API remains open with free keys (~100 req/min).
- **L7** (user): chose «Pixabay ahora (recomendado)» when asked which image route to take → `stock_images.py` now supports both providers: Pexels preferred when `PEXELS_API_KEY` is set, Pixabay via `PIXABAY_API_KEY`; image dicts carry a `source` field and PDF captions / bundle README credit the actual bank used.
- **L8** (user): after a live test against a real approved artifact («Nutrición para corredores amateur», job `e78be5be`), chose «Sí, extender hints (recomendado)» and «Leer también desde .env (código)» → `531676b` agent fitness hints (correr/corredor/running/maraton/nutricion/deporte/atleta, accent-free matching) + `eb211db` stock keys resolve env-first then `.env` via `Settings`. Backend suite: 523 passed. Re-test on the same artifact: bonus_plan now `[weekly_planner, checklist]`.
- **L9** (user, verbatim): «Bien, necesito tambien que agregues una vista previa en el front de todos los archivos que se generan, porque en este momento no estaria pudiendo ver nada de lo que se genero, la idea es que haya una vista previa y un boton para descargar el zip, yo digo zip pero por lo general los productos digitales se venden en ese formato ?» → S5 added; T8 (backend preview endpoints) + T9 (frontend preview UI); ZIP confirmed as the standard digital-product delivery format.