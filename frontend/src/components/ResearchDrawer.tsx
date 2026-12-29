import type { FormEvent } from 'react'
import type { ResearchJobPollResult } from '../research-job'
import { MATERIAL_MAX_LENGTH, extractResourceRequestItems } from '../research-job'

export type ResearchType = 'market_validation' | 'niche_discovery'

/**
 * Fixed inputs of the niche_discovery flow: the user no longer types a market
 * (that is what the research returns), the objective is always «selling
 * digital products» and the geography is always Latin America. Only the target
 * segment stays user-editable.
 */
export const NICHE_DISCOVERY_MARKET = 'productos digitales'
export const NICHE_DISCOVERY_OBJECTIVE =
  'Descubrir los mercados y nichos con mejores posibilidades de venta de productos digitales'
export const NICHE_DISCOVERY_GEOGRAPHY = 'Latinoamérica'

export interface ResearchDrawerProps {
  open: boolean
  loading: boolean
  researchType: ResearchType
  researchMarket: string
  researchTargetSegment: string
  researchObjective: string
  researchGeography: string
  previousResearchJobId: string | null
  onClose(): void
  onChangeType(value: ResearchType): void
  onChangeMarket(value: string): void
  onChangeTargetSegment(value: string): void
  onChangeObjective(value: string): void
  onChangeGeography(value: string): void
  onSubmit(event?: FormEvent): void
  /**
   * Live status of the active research job. When it is `needs_clarification`
   * the drawer shows the resource_request and the material-paste form instead
   * of the new-research form (research-human-in-the-loop S1).
   */
  jobStatus?: ResearchJobPollResult | null
  complementMaterial?: string
  complementSubmitting?: boolean
  complementError?: string | null
  onChangeComplementMaterial(value: string): void
  onSubmitComplement(event?: FormEvent): void
}

/**
 * Slide-in panel with the research form, moved out of the chat footer
 * (S1: research form lives in a drawer opened by a button).
 *
 * When the active job settles into `needs_clarification` the drawer becomes the
 * human-in-the-loop view: it lists the resource_request items (what / why /
 * suggested format) and collects the user-pasted material that resumes the
 * investigation via the complement route.
 */
export function ResearchDrawer(props: ResearchDrawerProps) {
  if (!props.open) return null

  if (props.jobStatus?.status === 'needs_clarification') {
    const items = extractResourceRequestItems(props.jobStatus.result ?? null)
    const material = props.complementMaterial ?? ''
    return (
      <>
        <div className="drawer-backdrop" onClick={props.onClose} />
        <aside className="research-drawer" role="dialog" aria-label="Material para la investigación">
          <div className="drawer-header">
            <h3>La investigación necesita tu material</h3>
            <button type="button" className="icon-button" aria-label="Cerrar formulario" onClick={props.onClose}>✕</button>
          </div>

          {items.length > 0 ? (
            <ul className="resource-request-list">
              {items.map((item, index) => (
                <li key={index}>
                  {item.what && <strong>{item.what}</strong>}
                  {item.why && <p>{item.why}</p>}
                  {item.suggested_format && <small>Formato sugerido: {item.suggested_format}</small>}
                </li>
              ))}
            </ul>
          ) : (
            <p className="deepen-hint">El agente pausó la investigación porque faltan datos y pide material adicional.</p>
          )}

          <form className="research-form" onSubmit={props.onSubmitComplement}>
            <label>
              Material (pegá el texto, 1–{MATERIAL_MAX_LENGTH} caracteres)
              <textarea
                value={material}
                onChange={event => props.onChangeComplementMaterial(event.target.value)}
                placeholder="Pegá acá el material que reunís: notas, datos, documentos de texto…"
                rows={6}
                disabled={props.complementSubmitting}
              />
              <small className="material-counter">{material.length} / {MATERIAL_MAX_LENGTH}</small>
            </label>
            {props.complementError && <p className="complement-error">{props.complementError}</p>}
            <button type="submit" disabled={props.complementSubmitting}>
              {props.complementSubmitting ? 'Enviando…' : 'Enviar material y continuar'}
            </button>
          </form>

          <p className="deepen-hint">Al enviar, la investigación continúa con tu material y regenera el informe.</p>
        </aside>
      </>
    )
  }

  return (
    <>
      <div className="drawer-backdrop" onClick={props.onClose} />
      <aside className="research-drawer" role="dialog" aria-label="Formulario de investigación">
        <div className="drawer-header">
          <h3>Investigación de mercado</h3>
          <button type="button" className="icon-button" aria-label="Cerrar formulario" onClick={props.onClose}>✕</button>
        </div>

        <form className="research-form" onSubmit={props.onSubmit}>
          <label>
            Tipo de investigación
            <select
              value={props.researchType}
              onChange={event => props.onChangeType(event.target.value as ResearchType)}
              disabled={props.loading}
            >
              <option value="market_validation">Producto / mercado específico</option>
              <option value="niche_discovery">Descubrimiento de nichos</option>
            </select>
          </label>
          {props.researchType === 'market_validation' && (
            <label>
              Mercado
              <input
                type="text"
                value={props.researchMarket}
                onChange={event => props.onChangeMarket(event.target.value)}
                placeholder="p. ej., fintech en Argentina"
                disabled={props.loading}
              />
            </label>
          )}
          <label>
            Segmento objetivo
            <input
              type="text"
              value={props.researchTargetSegment}
              onChange={event => props.onChangeTargetSegment(event.target.value)}
              placeholder={props.researchType === 'niche_discovery' ? 'p. ej., creadores de contenido, estudiantes' : 'p. ej., usuarios de billeteras digitales'}
              disabled={props.loading}
            />
          </label>
          {props.researchType === 'niche_discovery' ? (
            <>
              <div className="fixed-field">
                <span>Objetivo</span>
                <p>{NICHE_DISCOVERY_OBJECTIVE}</p>
              </div>
              <div className="fixed-field">
                <span>Geografía</span>
                <p>{NICHE_DISCOVERY_GEOGRAPHY}</p>
              </div>
            </>
          ) : (
            <>
              <label>
                Objetivo
                <textarea
                  value={props.researchObjective}
                  onChange={event => props.onChangeObjective(event.target.value)}
                  placeholder="¿Qué querés averiguar?"
                  rows={2}
                  disabled={props.loading}
                />
              </label>
              <label>
                Geografía (opcional)
                <input
                  type="text"
                  value={props.researchGeography}
                  onChange={event => props.onChangeGeography(event.target.value)}
                  placeholder="p. ej., Argentina"
                  disabled={props.loading}
                />
              </label>
            </>
          )}
          <button type="submit" disabled={props.loading}>
            {props.loading ? 'Registrando...' : props.previousResearchJobId ? 'Profundizar investigación' : 'Registrar investigación'}
          </button>
        </form>

        {props.researchType === 'niche_discovery' && (
          <p className="deepen-hint">Los mercados a descubrir son los con mejores posibilidades de venta de productos digitales en {NICHE_DISCOVERY_GEOGRAPHY}: el agente genera los nichos candidatos por vos, investiga cada uno y devuelve un ranking de los más rentables con un producto digital sugerido.</p>
        )}
        {props.previousResearchJobId && (
          <p className="deepen-hint">Profundizando la investigación anterior: se conservan los hallazgos previos y se diferencian los nuevos.</p>
        )}
      </aside>
    </>
  )
}
