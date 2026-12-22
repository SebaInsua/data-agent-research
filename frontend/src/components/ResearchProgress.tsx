import { useEffect, useState } from 'react'
import type { ResearchJobPollResult } from '../research-job'

export interface ResearchProgressProps {
  status: ResearchJobPollResult
  onCancel?: () => void
  cancelling?: boolean
}

const ASSISTANT_LABEL = 'ResearchFlow AI'

/**
 * Elapsed-time phase labels. The API does not expose the pipeline's exact stage,
 * so the label advances with elapsed time as an approximation of the real stages
 * (plan -> search sources -> analyze/write report).
 */
function phaseForElapsed(seconds: number): string {
  if (seconds < 45) return 'Planificando la búsqueda…'
  if (seconds < 180) return 'Buscando y recopilando fuentes…'
  return 'Analizando y redactando el informe…'
}

function formatElapsed(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return minutes > 0 ? `${minutes} min ${rest}s` : `${rest}s`
}

/**
 * Live progress card shown while a research job runs: what is being researched
 * (echoed from the request), elapsed time, and the current phase.
 */
export function ResearchProgress({ status, onCancel, cancelling }: ResearchProgressProps) {
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    const startedAt = status.created_at ? new Date(status.created_at).getTime() : Date.now()
    const update = () => setElapsed(Math.max(0, Math.floor((Date.now() - startedAt) / 1000)))
    update()
    const timer = setInterval(update, 1000)
    return () => clearInterval(timer)
  }, [status.created_at])

  const request = status.request_json ?? {}
  const market = typeof request.market === 'string' ? request.market : ''
  const segment = typeof request.target_segment === 'string' ? request.target_segment : ''
  const objective = typeof request.objective === 'string' ? request.objective : ''

  return (
    <div className="message assistant">
      <div className="message-role">{ASSISTANT_LABEL}</div>
      <div className="message-content">
        <div className="research-progress" role="status" aria-live="polite">
          <div className="research-progress-head">
            <span className="progress-spinner" aria-hidden="true" />
            <strong>Investigación en curso</strong>
            <span className="progress-elapsed">{formatElapsed(elapsed)}</span>
          </div>
          {(market || segment) && (
            <p className="progress-topic">{market}{segment ? ` · ${segment}` : ''}</p>
          )}
          {objective && <p className="progress-objective">{objective}</p>}
          <p className="progress-phase">{phaseForElapsed(elapsed)}</p>
          {status.pollingEndedWhileRunning && (
            <small>El seguimiento automático alcanzó el límite de intentos; la investigación continúa en el servidor.</small>
          )}
          {onCancel && (
            <button
              type="button"
              className="research-cancel-button"
              onClick={onCancel}
              disabled={cancelling}
            >
              {cancelling ? 'Cancelando…' : 'Cancelar investigación'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}