# Feature: research-quality

Improve end-to-end research output quality after the manual-test-polish feature closed.
Target: the Notion/Argentina probe produced a weak report (vendabilidad 0.0, social-media noise, query drift, geo false positives, zero trends evidence). This feature attacks those concrete quality defects.

## Specs

- **S1 — No social-media noise in evidence.** Evidence for market research must not be social-media/profile/podcast items. Observed offenders in the probe report: `api.substack.com` podcast RSS, `co.linkedin.com/in/...` profile, `x.com/...`, `instagram.com/p/...`, `facebook.com/...` (a boliche post), and generic template sites unrelated to the market (Slidesgo/Canva/SlidesCarnival PowerPoint templates).
- **S2 — No query drift.** Searching market `plantillas de Notion` must return Notion-related results, not generic PowerPoint/Google Slides/Canva templates. Generated queries must stay anchored to the market.
- **S3 — Sellability must evaluate commercial candidates.** The `vendabilidad` criterion scored `0.0` with rationale `0 candidatos comerciales evaluados. ... 0/0 candidatos validados en 2+ marketplaces`. For a market-research product this must surface real commercial candidates when they exist.
- **S4 — Geographic tagging must be accurate.** A `co.linkedin.com` (Colombia) result was tagged `geo=target_market` although geography was `Argentina`. Non-target-geography results must not be tagged as target-market.
- **S5 — Trends must contribute evidence when demand exists.** All 15 evidences were `[web]`; zero `[trends]`. pytrends works (verified installed and probeable), so when the market has demand signal the trends connector must feed the report.

## Tasks

- **T1 (S1-S5, explore, no commit):** DONE — read-only exploration confirmed root causes: S2 market-agnostic fixed queries, S1 no domain filtering, S4 substring geo tagging, S3/S5 `use_data_connectors` default lost in the contract-v1 execution mapping.
- **T2 (S1, route: fix, commit):** DONE — `81aae07`: `SOCIAL_NOISE_DOMAINS` blocklist (LinkedIn/X/Instagram/Facebook/TikTok/Substack) drops social noise in the evidence loop; Reddit and product sites kept.
- **T3 (S2, route: fix, commit):** DONE — `67684a9`: every demand/competitor fixed query now carries `"{market}"`; the problems area keeps its social/Forum experiment (noise filtered by T2).
- **T4 (S4, route: fix, commit):** DONE — `81aae07`: `_is_geo_relevant` matches the geography as a whole word (word-boundary regex), so larger words no longer tag.
- **T5 (S3+S5, route: fix, commit):** DONE — `eafb02c`: `_map_request_body_to_research_state` applies the schema default `use_data_connectors=True`, so Gumroad/Trends connectors run and commercial candidates + trend signals can appear.
- **T6 (S1-S5, verify, close):** DONE — end-to-end probe verified S1/S2/S3/S4 and the demand-signal fix; vendabilidad 0.0 → 7.0; RDD assess medium / reviewDue false.

## Log

- **L1 (user, verbatim):** «Bien veo lo mismo desde el front, necesito que ataquemos la calidad, hay que mejorar como sea la calidad»
- **L2 (evidence):** Probe job `6ed347e6-3b8a-4ba4-b083-297d9b95a7f5` (market `plantillas de Notion`, geography `Argentina`) artifact `38cd0ca3-4b6a-4905-9d1e-278194bc0659`: scores demanda 4.6 (geo 0/5), competencia 6.3 (geo 3/5), problemas 5.0 (geo 1/5), vendabilidad 0.0 (0 candidatos). 15 evidences, all `[web]`, 4 tagged `geo=target_market` (one is Colombia). Pipeline itself verified end-to-end (202 → succeeded → artifact completed → job `review_required`).
- **L3 (evidence):** T5 wiring fix committed `eafb02c` — `agent/app/main.py::_map_request_body_to_research_state` now `setdefault("use_data_connectors", True)`; 2 new mapping tests; agent suite 326 passed / 34 skipped.
- **L4 (evidence):** T2+T4 committed `81aae07` — `worker.py` `SOCIAL_NOISE_DOMAINS` blocklist + geo word-boundary; 5 new evidence-quality tests; agent suite 331 passed / 34 skipped.
- **L5 (evidence):** T3 committed `67684a9` — `planner.py` market-anchored demand/competitor queries; 1 new anchor test; agent suite 332 passed / 34 skipped.
- **L6 (evidence):** Probe job `91ca9fe4-e830-401c-9896-d16c92e3da4f` (market `plantillas de Notion`, geography `Argentina`) confirmed S1/S2/S4 fixed (evidence 35, noise 0, 20 commercial candidates) but vendabilidad stayed 0.0: `trend_signal` degraded (pytrends blocked by Google `/sorry/index`, both `geo=''` and `geo='AR'`) and `pageviews` degraded because `_candidate_titles` sent the raw phrases (`Plantillas de Notion`) which 404 on Wikimedia. Pivot: extract significant keywords, not whole phrases.
- **L7 (evidence):** Wikipedia pageviews fix committed `f90bc4b` — `wikipedia.py::_candidate_titles` now splits market/target_segment into significant words (STOPWORDS removed, market terms first, case-insensitive dedupe) so real articles resolve (e.g. `Notion` → 9014 views); 5 new extractor tests; `test_connectors.py` updated for market-first order; agent suite 337 passed / 34 skipped. Re-probe (job after restart) shows `EV src=pageviews .../wiki/Notion`, noise 0, vendabilidad 0.0 → 7.0, "Señales de demanda observadas: 2".
- **L8 (evidence, final verification):** User ran the same case from the front (job `813c621b-9ec5-447f-9e29-d381475be074`, market `plantillas de Notion`, geography `Argentina`): `review_required` / `report_status: completed`. Scores vs probe baseline — demanda 6.5 (probe 6.4), competencia 5.4 (probe 5.3), problemas 4.0 (probe 2.6), **vendabilidad 7.0 (= probe)**. Vendabilidad rationale: "20 candidatos comerciales evaluados. Saturación: high. 0/20 candidatos validados en 2+ marketplaces. Señales de demanda observadas: 3." Demand evidence: `pageviews Notion` 9014 views + `pageviews Plantillas` 261 views + one `trend_signal`.
- **L9 (open finding, not a defect of this feature):** the `trend_signal` evidence arrives with `data_mode=None` and interest 0, but an isolated pytrends test (`TrendReq(hl='es', tz=0)`, keyword `freelancers y creadores de contenido`) returns an **empty DataFrame** — Google Trends is still blocked by `/sorry/index` from this machine. So that Trends signal should not be carrying data; it likely comes from a cached/stale path or a web result mis-tagged. It does not change the verdict (vendabilidad is sustained by the Wikipedia pageviews), but it is a provenance inconsistency worth chasing in a follow-up feature if Trends is to stop counting as a demand signal.

## Status

**Feature CLOSED.** S1–S5 addressed; S5 remains **partial** (Trends blocked by Google, demand signal carried by Wikipedia pageviews). Commits on `feat/research-quality`: `eafb02c` (T5 wiring), `81aae07` (T2+T4 noise+geo), `67684a9` (T3 anchor), `f90bc4b` (S5 pageviews). RDD assess over `8534706..HEAD`: risk medium, reviewDue false. Push/merge for release v1 is a human decision.

**Optional follow-ups (future feature):** geographic coverage 0/27 in demand and 0/5 in problems (data availability, not a bug); 4 candidates with `sell=0.0 price=0.0` (no price data to extract); the `trend_signal` interest-0 provenance inconsistency above; 6 pre-existing frontend lint problems.