import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type { ExecutorBriefForm, ExecutorJobPollResult } from '../executor-job'
import { executorBriefChips, isExecutorLiveStatus } from '../executor-job'
import { ExecutorArtifactView } from '../executor-artifact'

export interface ExecutorDrawerProps {
  open: boolean
  loading: boolean
  brief: ExecutorBriefForm
  onBriefChange(field: keyof ExecutorBriefForm, value: string): void
  onSubmitBrief(event?: FormEvent): void
  activeExecutorJobId: string | null
  executorJobStatus: ExecutorJobPollResult | null
  executorPollError: string | null
  deciding: boolean
  decideComment: string
  onDecideCommentChange(value: string): void
  onDecide(decision: 'approved' | 'rejected'): void
  onClose(): void
}

const STATUS_LABELS: Record<string, string> = {
  submitted: 'En cola',
  executing: 'Generando',
  review_required: 'En revisión',
  approved: 'Aprobado',
  rejected: 'Rechazado',
  failed: 'Fallido',
  reconciliation_required: 'Reconciliando',
  cancelled: 'Cancelado',
}

function formatElapsed(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return minutes > 0 ? `${minutes} min ${rest}s` : `${rest}s`
}

/** Live progress card shown while the executor generates the artifact. */
function ExecutorProgress({ status }: { status: ExecutorJobPollResult }) {
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    const startedAt = status.created_at ? new Date(status.created_at).getTime() : Date.now()
    const update = () => setElapsed(Math.max(0, Math.floor((Date.now() - startedAt) / 1000)))
    update()
    const timer = setInterval(update, 1000)
    return () => clearInterval(timer)
  }, [status.created_at])

  return (
    <div className="executor-progress" role="status" aria-live="polite">
      <span className="progress-spinner" aria-hidden="true" />
      <span className="executor-progress-label">Generando el artefacto…</span>
      <span className="progress-elapsed">{formatElapsed(elapsed)}</span>
      {status.pollingEndedWhileRunning && (
        <small className="executor-progress-note">
          El seguimiento automático alcanzó el límite de intentos; la generación continúa en el servidor.
        </small>
      )}
    </div>
  )
}

function renderBriefForm(props: ExecutorDrawerProps) {
  return (
    <form className="executor-form" onSubmit={props.onSubmitBrief}>
      <label>
        Título del producto *
        <input
          type="text"
          value={props.brief.titleStem}
          onChange={event => props.onBriefChange('titleStem', event.target.value)}
          placeholder="p. ej., Recetario food trucks"
          disabled={props.loading}
          required
        />
      </label>
      <label>
        Tipo de producto
        <input
          type="text"
          value={props.brief.productType}
          onChange={event => props.onBriefChange('productType', event.target.value)}
          placeholder="p. ej., guía, recetario, plantilla"
          disabled={props.loading}
        />
      </label>
      <label>
        Marketplace
        <input
          type="text"
          value={props.brief.marketplace}
          onChange={event => props.onBriefChange('marketplace', event.target.value)}
          placeholder="p. ej., Gumroad"
          disabled={props.loading}
        />
      </label>
      <label>
        Nicho
        <input
          type="text"
          value={props.brief.niche}
          onChange={event => props.onBriefChange('niche', event.target.value)}
          placeholder="p. ej., food trucks, fitness, productividad"
          disabled={props.loading}
        />
      </label>
      <label>
        Audiencia
        <input
          type="text"
          value={props.brief.audience}
          onChange={event => props.onBriefChange('audience', event.target.value)}
          placeholder="¿Para quién es el producto?"
          disabled={props.loading}
        />
      </label>
      <label>
        Formato
        <input
          type="text"
          value={props.brief.format}
          onChange={event => props.onBriefChange('format', event.target.value)}
          placeholder="p. ej., PDF"
          disabled={props.loading}
        />
      </label>
      <label>
        Primera versión
        <input
          type="text"
          value={props.brief.firstVersion}
          onChange={event => props.onBriefChange('firstVersion', event.target.value)}
          placeholder="p. ej., 25 recetas"
          disabled={props.loading}
        />
      </label>
      <label>
        Diferenciación
        <textarea
          value={props.brief.differentiation}
          onChange={event => props.onBriefChange('differentiation', event.target.value)}
          placeholder="¿Qué lo hace distinto de lo que ya existe?"
          rows={2}
          disabled={props.loading}
        />
      </label>
      <button type="submit" disabled={props.loading || !props.brief.titleStem.trim()}>
        {props.loading ? 'Generando...' : 'Generar artefacto'}
      </button>
      <p className="executor-hint">
        El ejecutor genera la v1 del producto con el modelo. No publica nada: siempre queda tu revisión final (gate 2).
      </p>
    </form>
  )
}

function renderJobView(props: ExecutorDrawerProps) {
  const status = props.executorJobStatus

  if (props.executorPollError) {
    return (
      <div className="executor-error-card" role="alert">
        <strong>El ejecutor no pudo completarse.</strong>
        <span>{props.executorPollError}</span>
      </div>
    )
  }

  if (!status) {
    return <p className="loading-text">Preparando el ejecutor…</p>
  }

  const chips = executorBriefChips(status.request_json ?? {})
  const live = isExecutorLiveStatus(status.status)

  return (
    <div className="executor-job-view">
      {chips.length > 0 && (
        <section className="executor-card" aria-label="Brief enviado">
          <h4>Brief</h4>
          <div className="executor-chips">
            {chips.map((chip, index) => (
              <span className="executor-chip" key={index}>{chip}</span>
            ))}
          </div>
        </section>
      )}

      {live && <ExecutorProgress status={status} />}

      {status.result && (
        <section className="executor-card" aria-label="Artefacto generado">
          <h4>Artefacto · versión {status.result.version}</h4>
          <ExecutorArtifactView result={status.result} />
        </section>
      )}

      {status.status === 'review_required' && status.result && (
        <section className="executor-gate" aria-label="Decisión sobre el artefacto">
          <span className="executor-version">
            Gate 2 · artifact_version_id {status.result.artifact_id.slice(0, 8)}…{status.result.artifact_id.slice(-4)} · versión {status.result.version}
          </span>
          <label>
            Comentario (opcional)
            <input
              type="text"
              value={props.decideComment}
              onChange={event => props.onDecideCommentChange(event.target.value)}
              placeholder="Por qué aprobás o rechazás…"
              disabled={props.deciding}
            />
          </label>
          <div className="executor-gate-actions">
            <button
              type="button"
              className="executor-btn executor-btn-primary"
              disabled={props.deciding}
              onClick={() => props.onDecide('approved')}
            >
              {props.deciding ? '...' : 'Aprobar'}
            </button>
            <button
              type="button"
              className="executor-btn executor-btn-danger"
              disabled={props.deciding}
              onClick={() => props.onDecide('rejected')}
            >
              {props.deciding ? '...' : 'Rechazar'}
            </button>
          </div>
        </section>
      )}

      {status.status === 'approved' && (
        <p className="executor-decided executor-decided-approved">Artefacto aprobado. Queda registrado como versión vigente.</p>
      )}
      {status.status === 'rejected' && (
        <p className="executor-decided executor-decided-rejected">Artefacto rechazado. Podés registrar un nuevo trabajo para iterar.</p>
      )}

      {(status.status === 'failed' || status.status === 'cancelled') && (
        <p className="executor-decided executor-decided-failed">
          El ejecutor no pudo completar el trabajo (estado: {status.status}).
        </p>
      )}
    </div>
  )
}

/**
 * Slide-in executor panel (direction 01 · panel lateral). Shows the brief form when
 * there is no active job, and the live job view (status, artifact, gate-2 decision)
 * once a job exists. Mirrors the ResearchDrawer overlay pattern.
 */
export function ExecutorDrawer(props: ExecutorDrawerProps) {
  if (!props.open) return null

  const hasActiveJob = props.activeExecutorJobId !== null
  const status = props.executorJobStatus
  const badgeLabel = status ? STATUS_LABELS[status.status] ?? status.status : null

  return (
    <>
      <div className="drawer-backdrop" onClick={props.onClose} />
      <aside className="executor-drawer" role="dialog" aria-label="Panel del ejecutor">
        <div className="drawer-header">
          <h3>Ejecutor</h3>
          <div className="executor-header-actions">
            {badgeLabel && (
              <span className={`executor-badge executor-badge-${hasActiveJob && status ? status.status : 'idle'}`}>
                {badgeLabel}
              </span>
            )}
            <button type="button" className="icon-button" aria-label="Cerrar panel del ejecutor" onClick={props.onClose}>✕</button>
          </div>
        </div>

        {hasActiveJob ? renderJobView(props) : renderBriefForm(props)}
      </aside>
    </>
  )
}