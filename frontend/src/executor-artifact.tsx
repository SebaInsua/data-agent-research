import { useMemo } from 'react'
import type { ExecutorArtifactResult } from './executor-job'
import { renderMarkdown } from './markdown'

// Defensive readers: the product JSONB is produced by the Agent and must never be
// assumed well-formed. Anything missing renders as absent, never fabricated.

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

const REPORT_STATUS_LABELS: Record<string, string> = {
  completed: 'Completado',
  completed_with_warnings: 'Completado con advertencias',
}

function MarkdownText({ content }: { content: string }) {
  const html = useMemo(() => renderMarkdown(content), [content])
  return <div className="markdown-body" dangerouslySetInnerHTML={{ __html: html }} />
}

/**
 * Renders the executor artifact's `product_jsonb` (spec + generated content).
 *
 * Honest degradation: sections the model could not draft are recorded in `errors`
 * and surfaced here as missing — no text is ever invented to fill the gap.
 */
export function ExecutorArtifactView({ result }: { result: ExecutorArtifactResult }) {
  const product = asRecord(result.product_jsonb) ?? {}
  const spec = asRecord(product.spec) ?? {}
  const metadata = asRecord(product.metadata)
  const provenance = asRecord(product.provenance)
  const content = asList(product.content)
  const errors = asList(product.errors)
  const warnings = asList(product.warnings)

  const title = asString(spec.title)
  const audience = asString(spec.audience)
  const productType = asString(spec.product_type)
  const marketplace = asString(spec.marketplace)
  const niche = asString(spec.niche)
  const format = asString(spec.format)
  const firstVersion = asString(spec.first_version)
  const outlineSource = asString(provenance?.outline) ?? asString(spec.outline_source)
  const generatedSections = asNumber(metadata?.generated_sections) ?? content.length

  const statusLabel = REPORT_STATUS_LABELS[result.report_status] ?? result.report_status
  const chips = [productType, marketplace, niche, format, firstVersion].filter(
    (chip): chip is string => chip !== null,
  )

  return (
    <div className="executor-artifact">
      <div className="executor-artifact-header">
        <span className={`executor-report-status executor-report-status-${result.report_status}`}>
          {statusLabel}
        </span>
        <h4 className="executor-artifact-title">{title ?? 'Producto'}</h4>
        {audience && <p className="executor-artifact-audience">{audience}</p>}
        {chips.length > 0 && (
          <div className="executor-chips">
            {chips.map((chip, index) => (
              <span className="executor-chip" key={index}>{chip}</span>
            ))}
          </div>
        )}
      </div>

      {content.length > 0 && (
        <section className="executor-sections" aria-label="Contenido generado">
          {content.map((item, index) => {
            const record = asRecord(item)
            const sectionTitle = record ? asString(record.title) : null
            const body = record ? asString(record.body) : null
            return (
              <article className="executor-section" key={index}>
                <h5 className="executor-section-title">{sectionTitle ?? `Sección ${index + 1}`}</h5>
                {body ? (
                  <MarkdownText content={body} />
                ) : (
                  <p className="executor-section-empty">Esta sección no tiene contenido.</p>
                )}
              </article>
            )
          })}
        </section>
      )}

      {errors.length > 0 && (
        <div className="executor-error-card" role="alert">
          <strong>
            {errors.length === 1 ? '1 sección no pudo generarse' : `${errors.length} secciones no pudieron generarse`}
          </strong>
          <ul className="executor-error-list">
            {errors.map((item, index) => (
              <li key={index}>{asString(item) ?? String(item)}</li>
            ))}
          </ul>
          <span className="executor-error-note">No se fabricó texto; esas secciones faltan en esta versión.</span>
        </div>
      )}

      {warnings.length > 0 && (
        <div className="executor-warning-card">
          <strong>Advertencias</strong>
          <ul className="executor-error-list">
            {warnings.map((item, index) => (
              <li key={index}>{asString(item) ?? String(item)}</li>
            ))}
          </ul>
        </div>
      )}

      {content.length === 0 && errors.length === 0 && (
        <p className="executor-artifact-empty">El artefacto no contiene secciones generadas.</p>
      )}

      <p className="executor-artifact-meta">
        <small>
          Versión {result.version} · {generatedSections} sección(es) generada(s)
          {outlineSource ? ` · outline: ${outlineSource}` : ''}
        </small>
      </p>
    </div>
  )
}