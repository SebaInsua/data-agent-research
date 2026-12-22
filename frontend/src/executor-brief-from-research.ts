import type { ExecutorBriefForm } from './executor-job';

/**
 * Deterministic mapping from a research artifact's `report_jsonb` to the
 * executor brief form (frontend-only; no backend/agent changes). The produced
 * form pre-fills the executor drawer and stays editable before submit.
 *
 * Mapping rules are recorded in odd/tasks/executor-research-brief.md (Specs S2).
 */

function asRecord(value: unknown): Record<string, unknown> | null {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return null;
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

/** First non-empty finding, used as differentiation fallback. */
function firstFinding(report: Record<string, unknown>): string {
  for (const item of asList(report.findings)) {
    const text = asString(item);
    if (text) return text;
  }
  return '';
}

/** executive_summary is the value-proposition seed; findings[0] is the fallback. */
function differentiationFrom(report: Record<string, unknown>): string {
  return asString(report.executive_summary) || firstFinding(report);
}

export interface ResearchNicheOption {
  /** Position inside report.niche_ranking, so App can resolve the exact record. */
  index: number;
  /** suggested_product when present, otherwise the niche name. */
  label: string;
}

/**
 * List the niches of `niche_ranking` for the action row. Entries without a
 * usable label are skipped; `index` always matches the source array position.
 */
export function listResearchNiches(reportJsonb: Record<string, unknown> | null | undefined): ResearchNicheOption[] {
  const report = asRecord(reportJsonb) ?? {};
  const options: ResearchNicheOption[] = [];
  asList(report.niche_ranking).forEach((item, index) => {
    const record = asRecord(item);
    if (!record) return;
    const label = asString(record.suggested_product) || asString(record.niche);
    if (label) options.push({ index, label });
  });
  return options;
}

/**
 * Whole-report mapping (e.g. market_validation without niche ranking):
 * title_stem and marketplace come from `market`, audience from
 * `target_segment`. Remaining fields stay empty (executor defaults apply;
 * the user edits them in the drawer).
 */
export function buildBriefFromReport(reportJsonb: Record<string, unknown> | null | undefined): ExecutorBriefForm {
  const report = asRecord(reportJsonb) ?? {};
  const market = asString(report.market);
  return {
    titleStem: market,
    productType: '',
    marketplace: market,
    niche: '',
    audience: asString(report.target_segment),
    format: '',
    firstVersion: '',
    differentiation: differentiationFrom(report),
  };
}

/**
 * Niche mapping: overrides title_stem (suggested_product ?? niche) and niche
 * on top of the whole-report mapping. Invalid indexes fall back to the
 * whole-report mapping (defensive; the UI only offers valid indexes).
 */
export function buildBriefFromNiche(
  reportJsonb: Record<string, unknown> | null | undefined,
  nicheIndex: number,
): ExecutorBriefForm {
  const report = asRecord(reportJsonb) ?? {};
  const base = buildBriefFromReport(report);
  const records = asList(report.niche_ranking);
  const record = nicheIndex >= 0 && nicheIndex < records.length ? asRecord(records[nicheIndex]) : null;
  if (!record) return base;
  const niche = asString(record.niche);
  const suggested = asString(record.suggested_product);
  return {
    ...base,
    titleStem: suggested || niche || base.titleStem,
    niche: niche || base.niche,
  };
}