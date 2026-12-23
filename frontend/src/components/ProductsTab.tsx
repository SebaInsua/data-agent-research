import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { Conversation } from '../types'
import type { ExecutorJobStatusResponse } from '../executor-job'
import type { ApiFn, ProductItem, ProductJobSummary } from '../product'
import { isProductLive, productStatusLabel, productTitle } from '../product'
import { ProductSplitView } from './ProductSplitView'

export interface ProductsTabProps {
  conversations: Conversation[]
  api: ApiFn
  /** Bumped by App when a new executor job is submitted, forcing a refresh. */
  refreshKey: number
}

const POLL_INTERVAL_MS = 5000

/**
 * Productos gallery (T3/S2, D1): lists executor jobs across conversations with
 * status mapping — «En revisión» carries the gate-2 Aprobar/Rechazar buttons
 * (moved out of the chat/drawer), «Aprobado» opens the 50/50 split view, and
 * live jobs show «En progreso» with status polling.
 */
export function ProductsTab(props: ProductsTabProps) {
  const [items, setItems] = useState<ProductItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [openJobId, setOpenJobId] = useState<string | null>(null)
  const [decidingJobId, setDecidingJobId] = useState<string | null>(null)
  const [comments, setComments] = useState<Record<string, string>>({})
  const [toast, setToast] = useState('')

  // api is recreated each App render; keep the latest in a ref so the load/poll
  // effects do not restart on every keystroke elsewhere in the app.
  const apiRef = useRef(props.api)
  useEffect(() => {
    apiRef.current = props.api
  })

  const itemsRef = useRef<ProductItem[]>([])
  useEffect(() => {
    itemsRef.current = items
  }, [items])

  const toastTimer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(toastTimer.current), [])

  function showToast(text: string) {
    setToast(text)
    window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(''), 2600)
  }

  // Load on open/refreshKey, then poll while any job is still generating. The
  // refresh body lives inside the effect (async continuation only, no synchronous
  // setState in the effect body) — the pattern the existing pollers in App.tsx use.
  useEffect(() => {
    const controller = new AbortController()

    async function refreshAll() {
      // Re-list executor jobs across all conversations, newest first.
      const collected: ProductItem[] = []
      await Promise.all(
        props.conversations.map(async conversation => {
          try {
            const response = await apiRef.current(`/executor-jobs?conversation_id=${conversation.id}`, { signal: controller.signal })
            const jobs = (await response.json()) as ProductJobSummary[]
            if (Array.isArray(jobs)) {
              collected.push(...jobs.map(job => ({ job, detail: null })))
            }
          } catch {
            // Best effort per conversation: the gallery stays usable without it.
          }
        }),
      )
      if (controller.signal.aborted) return
      collected.sort((a, b) => b.job.updated_at.localeCompare(a.job.updated_at))
      // Keep details already fetched for jobs still present (gate-2 artifact ids).
      const known = new Map(itemsRef.current.map(item => [item.job.job_id, item]))
      const listed = collected.map(item => ({ ...item, detail: known.get(item.job.job_id)?.detail ?? null }))
      setItems(listed)

      // Fetch full detail for review_required jobs so gate-2 has the artifact_id.
      const pending = listed.filter(item => item.job.status === 'review_required' && item.detail === null)
      if (pending.length > 0) {
        await Promise.all(
          pending.map(async item => {
            try {
              const response = await apiRef.current(`/executor-jobs/${item.job.job_id}`, { signal: controller.signal })
              const detail = (await response.json()) as ExecutorJobStatusResponse
              if (controller.signal.aborted) return
              setItems(previous =>
                previous.map(existing =>
                  existing.job.job_id === item.job.job_id ? { ...existing, detail } : existing,
                ),
              )
            } catch {
              // Best effort: the card still shows «En revisión»; retry on the next poll.
            }
          }),
        )
      }
      if (!controller.signal.aborted) setLoading(false)
    }

    void refreshAll()

    const timer = window.setInterval(() => {
      if (itemsRef.current.some(item => isProductLive(item.job.status))) {
        void refreshAll()
      }
    }, POLL_INTERVAL_MS)

    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
    // props.conversations/api identity churn would restart polling on every
    // keystroke elsewhere in the app; key on the refresh signal only and read
    // the latest values through refs (mirrors the App.tsx pollers).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.refreshKey])

  /** Gate-2 decision (D1): POST /executor-jobs/{job_id}/decisions from the card. */
  async function decide(item: ProductItem, decision: 'approved' | 'rejected') {
    if (decidingJobId) return
    setDecidingJobId(item.job.job_id)
    setError('')
    const title = productTitle(item.job.request_json)
    try {
      let artifactId = item.detail?.result?.artifact_id ?? null
      if (!artifactId) {
        const response = await apiRef.current(`/executor-jobs/${item.job.job_id}`)
        const detail = (await response.json()) as ExecutorJobStatusResponse
        artifactId = detail.result?.artifact_id ?? null
        setItems(previous =>
          previous.map(existing =>
            existing.job.job_id === item.job.job_id ? { ...existing, detail } : existing,
          ),
        )
      }
      if (!artifactId) throw new Error('El artefacto todavía no está disponible para decidir.')
      await apiRef.current(`/executor-jobs/${item.job.job_id}/decisions`, {
        method: 'POST',
        body: JSON.stringify({
          artifact_version_id: artifactId,
          decision,
          comment: (comments[item.job.job_id] ?? '').trim() || null,
        }),
      })
      // Refresh this job so the card reflects the new state (approved/rejected).
      const response = await apiRef.current(`/executor-jobs/${item.job.job_id}`)
      const detail = (await response.json()) as ExecutorJobStatusResponse
      setItems(previous =>
        previous.map(existing =>
          existing.job.job_id === item.job.job_id
            ? {
                job: {
                  ...existing.job,
                  status: detail.status,
                  current_version: detail.current_version,
                  updated_at: detail.updated_at,
                },
                detail,
              }
            : existing,
        ),
      )
      setComments(previous => {
        const next = { ...previous }
        delete next[item.job.job_id]
        return next
      })
      showToast(
        decision === 'approved'
          ? `Gate 2: «${title}» aprobada. Ya es un producto.`
          : `Gate 2: «${title}» rechazada. Podés pedir una nueva generación.`,
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo registrar la decisión.')
    } finally {
      setDecidingJobId(null)
    }
  }

  const openItem = openJobId ? items.find(item => item.job.job_id === openJobId) ?? null : null

  function renderCard(item: ProductItem) {
    const { job } = item
    const title = productTitle(job.request_json)
    const live = isProductLive(job.status)
    const busy = decidingJobId === job.job_id

    let chip: ReactNode
    let description: ReactNode
    let actions: ReactNode = null

    if (job.status === 'approved') {
      chip = <span className="product-chip product-chip-ok">Aprobado</span>
      description = (
        <>
          Versión {job.current_version ?? '—'} · PDF listo. Abrilo para trabajarlo con el agente en la vista dividida.
        </>
      )
      actions = (
        <div className="card-actions">
          <button type="button" className="btn btn-primary" onClick={() => setOpenJobId(job.job_id)}>
            Abrir y trabajar
          </button>
        </div>
      )
    } else if (job.status === 'review_required') {
      chip = (
        <span className="product-chip product-chip-review">
          <span className="chip-pulse" aria-hidden="true" />
          En revisión · gate 2
        </span>
      )
      description = <>Espera tu decisión para convertirse en producto.</>
      actions = (
        <div className="card-gate">
          <label className="card-gate-label">
            Comentario (opcional)
            <input
              type="text"
              value={comments[job.job_id] ?? ''}
              onChange={event =>
                setComments(previous => ({ ...previous, [job.job_id]: event.target.value }))
              }
              placeholder="Por qué aprobás o rechazás…"
              disabled={busy}
            />
          </label>
          <div className="card-actions">
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void decide(item, 'approved')}>
              {busy ? '...' : 'Aprobar'}
            </button>
            <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void decide(item, 'rejected')}>
              {busy ? '...' : 'Rechazar'}
            </button>
          </div>
        </div>
      )
    } else if (live) {
      chip = (
        <span className="product-chip product-chip-running">
          <span className="chip-spin" aria-hidden="true" />
          {productStatusLabel(job.status)}
        </span>
      )
      description = <>Generando contenido… El producto aparecerá acá cuando termine.</>
    } else if (job.status === 'rejected') {
      chip = <span className="product-chip product-chip-rejected">Rechazado</span>
      description = <>Podés pedir una nueva generación desde la investigación original.</>
    } else {
      chip = <span className="product-chip product-chip-failed">{productStatusLabel(job.status)}</span>
      description = <>El ejecutor no pudo completar el trabajo. Podés registrarlo de nuevo.</>
    }

    return (
      <article className="product-card" key={job.job_id}>
        {chip}
        <h2 title={title}>{title}</h2>
        <p className="product-card-desc">{description}</p>
        {actions}
      </article>
    )
  }

  return (
    <section className="products-content" aria-label="Productos">
      <h1>Productos</h1>
      <p className="products-lead">
        Todo lo generado desde tus investigaciones. Revisá, aprobá y abrí cada producto para trabajarlo con el agente.
      </p>

      {error && <div className="error-message" role="alert">{error}</div>}

      {loading && items.length === 0 ? (
        <p className="empty-note">Cargando productos…</p>
      ) : items.length === 0 ? (
        <p className="empty-note">
          Todavía no hay productos. Lanzá el ejecutor desde una investigación (botón «Ejecutar») y el producto
          aparecerá acá: primero en revisión, después aprobado y abrible con el agente.
        </p>
      ) : (
        <div className="products-grid">{items.map(renderCard)}</div>
      )}

      <p className="products-note">
        «Abrir y trabajar» lleva a la vista dividida: mitad producto (visor PDF), mitad chat con el agente que puede
        cambiarlo.
      </p>

      {openItem && (
        <ProductSplitView job={openItem.job} api={props.api} onClose={() => setOpenJobId(null)} />
      )}

      {toast && (
        <div className="toast toast-show" role="status">
          {toast}
        </div>
      )}
    </section>
  )
}