import type { ResearchArtifactResult } from './research-job'

function asRecord(value: unknown): Record<string, unknown> | null {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    return value as Record<string, unknown>
  }
  return null
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

const STATUS_LABELS: Record<string, string> = {
  completed: 'Completado',
  completed_with_warnings: 'Completado con advertencias',
  insufficient_evidence: 'Evidencia insuficiente',
}

/**
 * Renders a research artifact's `report_jsonb` using the real report shape
 * (market, scores, evidence, findings, limitations, continuation). Replaces the
 * previous raw-JSON `<pre>` fallback, which only matched a `title`/`summary`/
 * `sections` layout the research pipeline never emits.
 */
export function ResearchReportView({ result }: { result: ResearchArtifactResult }) {
  const report = asRecord(result.report_jsonb) ?? {}
  const market = asString(report.market)
  const targetSegment = asString(report.target_segment)
  const objective = asString(report.objective)
  const executiveSummary = asString(report.executive_summary)
  const scores = asList(report.scores)
  const findings = asList(report.findings)
  const evidence = asList(report.evidence)
  const limitations = asList(report.limitations)
  const continuation = asRecord(report.continuation)
  const nicheRanking = asList(report.niche_ranking)
  const evidenceCount = asNumber(report.evidence_count) ?? evidence.length

  const statusLabel = STATUS_LABELS[result.report_status] ?? result.report_status

  return (
    <div className="research-report">
      <div className="research-report-header">
        <span className={`report-status report-status-${result.report_status}`}>{statusLabel}</span>
        {market && <h4 className="research-market">{market}</h4>}
        {targetSegment && <p className="research-segment">{targetSegment}</p>}
      </div>

      {executiveSummary && <p className="research-summary">{executiveSummary}</p>}
      {objective && (
        <p className="research-objective">
          <strong>Objetivo:</strong> {objective}
        </p>
      )}

      {nicheRanking.length > 0 && (
        <section className="research-niche-ranking">
          <h5>Nichos más rentables</h5>
          {nicheRanking.map((item, index) => {
            const record = asRecord(item)
            if (!record) return null
            const rank = asNumber(record.rank)
            const niche = asString(record.niche)
            const score = asNumber(record.score)
            const scoreBasis = asString(record.score_basis)
            const suggestedProduct = asString(record.suggested_product)
            const price = asNumber(record.price)
            const currency = asString(record.currency)
            const itemEvidenceCount = asNumber(record.evidence_count)
            return (
              <div className="niche-card" key={rank ?? index}>
                <div className="score-card-header">
                  <strong className="score-criterion">#{rank ?? index + 1} {niche ?? 'Nicho'}</strong>
                  {score !== null && <span className="score-value">{score.toFixed(1)}</span>}
                  {scoreBasis && (
                    <span className="score-evidence">
                      {scoreBasis === 'sellability' ? 'sellability' : 'soporte de evidencia'}
                    </span>
                  )}
                </div>
                {suggestedProduct && <p className="score-rationale">Producto sugerido: {suggestedProduct}</p>}
                {(price !== null || itemEvidenceCount !== null) && (
                  <small className="evidence-meta">
                    {[
                      price !== null ? `${currency ? `${currency} ` : ''}${price}` : null,
                      itemEvidenceCount !== null ? `${itemEvidenceCount} evidencias` : null,
                    ].filter(Boolean).join(' · ')}
                  </small>
                )}
              </div>
            )
          })}
        </section>
      )}

      {scores.length > 0 && (
        <section className="research-scores">
          <h5>Puntajes</h5>
          {scores.map((item, index) => {
            const record = asRecord(item)
            if (!record) return null
            const criterion = asString(record.criterion)
            const score = asNumber(record.score)
            const itemEvidenceCount = asNumber(record.evidence_count)
            const rationale = asString(record.rationale)
            return (
              <div className="score-card" key={index}>
                <div className="score-card-header">
                  <strong className="score-criterion">{criterion ?? 'Criterio'}</strong>
                  {score !== null && <span className="score-value">{score.toFixed(1)}</span>}
                  {itemEvidenceCount !== null && (
                    <span className="score-evidence">{itemEvidenceCount} evidencias</span>
                  )}
                </div>
                {rationale && <p className="score-rationale">{rationale}</p>}
              </div>
            )
          })}
        </section>
      )}

      {findings.length > 0 && (
        <section className="research-findings">
          <h5>Hallazgos</h5>
          <ul>
            {findings.map((item, index) => (
              <li key={index}>{asString(item) ?? String(item)}</li>
            ))}
          </ul>
        </section>
      )}

      {evidence.length > 0 && (
        <details className="research-evidence">
          <summary>{evidenceCount} evidencias</summary>
          <div className="evidence-list">
            {evidence.map((item, index) => {
              const record = asRecord(item)
              if (!record) return null
              const title = asString(record.title)
              const url = asString(record.url)
              const area = asString(record.area)
              const confidence = asString(record.confidence)
              const meta = [area, confidence ? `confianza ${confidence}` : null]
                .filter(Boolean)
                .join(' · ')
              return (
                <div className="evidence-item" key={index}>
                  {url ? (
                    <a href={url} target="_blank" rel="noopener noreferrer">{title ?? url}</a>
                  ) : (
                    <span>{title ?? 'Evidencia'}</span>
                  )}
                  {meta && <small className="evidence-meta">{meta}</small>}
                </div>
              )
            })}
          </div>
        </details>
      )}

      {limitations.length > 0 && (
        <section className="research-limitations">
          <h5>Limitaciones</h5>
          <ul>
            {limitations.map((item, index) => (
              <li key={index}>{asString(item) ?? String(item)}</li>
            ))}
          </ul>
        </section>
      )}

      {continuation && (
        <p className="research-continuation">
          <small>
            Profundización de una investigación previa
            {asNumber(continuation.prior_evidence_count) !== null
              ? ` (${asNumber(continuation.prior_evidence_count)} evidencias previas)`
              : ''}
            .
          </small>
        </p>
      )}
    </div>
  )
}