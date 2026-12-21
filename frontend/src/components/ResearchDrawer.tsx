import type { FormEvent } from 'react'

export type ResearchType = 'market_validation' | 'niche_discovery'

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
}

/**
 * Slide-in panel with the research form, moved out of the chat footer
 * (S1: research form lives in a drawer opened by a button).
 */
export function ResearchDrawer(props: ResearchDrawerProps) {
  if (!props.open) return null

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
          <label>
            {props.researchType === 'niche_discovery' ? 'Categoría base' : 'Mercado'}
            <input
              type="text"
              value={props.researchMarket}
              onChange={event => props.onChangeMarket(event.target.value)}
              placeholder={props.researchType === 'niche_discovery' ? 'p. ej., productos digitales, plantillas, educación' : 'p. ej., fintech en Argentina'}
              disabled={props.loading}
            />
          </label>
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
          <label>
            Objetivo
            <textarea
              value={props.researchObjective}
              onChange={event => props.onChangeObjective(event.target.value)}
              placeholder={props.researchType === 'niche_discovery' ? '¿Qué nichos rentables buscás y para qué tipo de producto digital?' : '¿Qué querés averiguar?'}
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
          <button type="submit" disabled={props.loading}>
            {props.loading ? 'Registrando...' : props.previousResearchJobId ? 'Profundizar investigación' : 'Registrar investigación'}
          </button>
        </form>

        {props.researchType === 'niche_discovery' && (
          <p className="deepen-hint">El agente genera los nichos candidatos por vos, investiga cada uno y devuelve un ranking de los más rentables con un producto digital sugerido.</p>
        )}
        {props.previousResearchJobId && (
          <p className="deepen-hint">Profundizando la investigación anterior: se conservan los hallazgos previos y se diferencian los nuevos.</p>
        )}
      </aside>
    </>
  )
}
