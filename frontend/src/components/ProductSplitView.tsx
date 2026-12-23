import { useEffect, useRef, useState } from 'react'
import type { ApiFn, ProductJobSummary } from '../product'
import { countPdfPages, downloadProductBundle, downloadProductPdf, productTitle } from '../product'
import { ProductChat } from './ProductChat'

export interface ProductSplitViewProps {
  job: ProductJobSummary
  api: ApiFn
  onClose(): void
}

/**
 * 50/50 split view for an approved product (T4/S3, S5): embedded PDF viewer on
 * the left (blob fetched with the Authorization header, object URL in an
 * iframe, chrome bar with a page counter label and a download button) and the
 * product agent chat on the right. The viewer re-fetches the blob whenever the
 * agent applies a change (new version).
 */
export function ProductSplitView(props: ProductSplitViewProps) {
  const { job } = props
  const title = productTitle(job.request_json)

  const [pdfUrl, setPdfUrl] = useState<string | null>(null)
  const [pdfPages, setPdfPages] = useState(0)
  const [pdfLoading, setPdfLoading] = useState(true)
  const [pdfError, setPdfError] = useState('')
  const [pdfReload, setPdfReload] = useState(0)
  const [version, setVersion] = useState<number | null>(job.current_version)
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState('')
  const [zipDownloading, setZipDownloading] = useState(false)
  const [zipError, setZipError] = useState('')

  // api is recreated each App render; keep the latest in a ref so the PDF
  // effect keys on the job and reload counter only.
  const apiRef = useRef(props.api)
  useEffect(() => {
    apiRef.current = props.api
  })

  // Tracks the live object URL so it can be revoked when replaced or on unmount.
  const pdfUrlRef = useRef<string | null>(null)

  // Close on Escape (artboard interaction), mirroring the drawers.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') props.onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })

  // Fetch the PDF blob (authenticated) into an object URL; re-runs on reload.
  // The load body lives inside the effect with state updates only in async
  // continuations (react-hooks/set-state-in-effect); on reload the previous
  // blob stays visible until the new version arrives.
  useEffect(() => {
    const controller = new AbortController()

    async function loadPdf() {
      try {
        const response = await apiRef.current(`/executor-jobs/${job.job_id}/product`, { signal: controller.signal })
        const blob = await response.blob()
        // Never let a stale load land after the controller aborted.
        if (controller.signal.aborted) return
        if (pdfUrlRef.current) URL.revokeObjectURL(pdfUrlRef.current)
        const url = URL.createObjectURL(blob)
        pdfUrlRef.current = url
        setPdfError('')
        setPdfUrl(url)
        setPdfPages(await countPdfPages(blob))
        setPdfLoading(false)
      } catch (err) {
        if (controller.signal.aborted) return
        setPdfLoading(false)
        setPdfError(err instanceof Error ? err.message : 'No se pudo cargar el PDF del producto.')
      }
    }

    void loadPdf()
    return () => controller.abort()
    // job.job_id/pdfReload key the load; api identity churn would restart it on
    // every render, so read it through the ref.
  }, [job.job_id, pdfReload])

  // Revoke the object URL on unmount.
  useEffect(
    () => () => {
      if (pdfUrlRef.current) URL.revokeObjectURL(pdfUrlRef.current)
    },
    [],
  )

  function handleAgentChange(newVersion: number) {
    setVersion(newVersion)
    setPdfReload(previous => previous + 1)
  }

  async function handleDownload() {
    if (downloading) return
    setDownloading(true)
    setDownloadError('')
    try {
      await downloadProductPdf(apiRef.current, job.job_id, `${title}.pdf`)
    } catch (err) {
      setDownloadError(err instanceof Error ? err.message : 'No se pudo descargar el PDF.')
    } finally {
      setDownloading(false)
    }
  }

  async function handleDownloadZip() {
    if (zipDownloading) return
    setZipDownloading(true)
    setZipError('')
    try {
      await downloadProductBundle(apiRef.current, job.job_id, `${title}.zip`)
    } catch (err) {
      setZipError(err instanceof Error ? err.message : 'No se pudo descargar el ZIP.')
    } finally {
      setZipDownloading(false)
    }
  }

  const pageLabel = pdfLoading
    ? 'Cargando el PDF…'
    : pdfError
      ? 'PDF no disponible'
      : pdfPages > 0
        ? `Página 1 de ${pdfPages}`
        : 'Visor PDF embebido'

  return (
    <div
      className="split-overlay"
      onClick={event => {
        if (event.target === event.currentTarget) props.onClose()
      }}
    >
      <div className="split-panel" role="dialog" aria-modal="true" aria-label={`Producto: ${title}`}>
        <header className="productbar">
          <h1>{title}</h1>
          <span className="product-chip product-chip-ok">Aprobado · v{version ?? job.current_version ?? '—'}</span>
          <span className="product-meta">
            PDF{pdfPages > 0 ? ` · ${pdfPages} página${pdfPages === 1 ? '' : 's'}` : ''}
          </span>
          <span className="spacer" />
          <button type="button" className="icon-button" aria-label="Cerrar vista del producto" onClick={props.onClose}>
            ✕
          </button>
        </header>

        <main className="split">
          <section className="pane" aria-label="Visor del producto">
            <div className="viewer">
              <div className="viewer-bar">
                <span className="viewer-page-label" aria-live="polite">{pageLabel}</span>
                <span className="spacer" />
                {zipError && <small className="error viewer-download-error">{zipError}</small>}
                {downloadError && <small className="error viewer-download-error">{downloadError}</small>}
                <button
                  type="button"
                  className="btn"
                  onClick={() => void handleDownloadZip()}
                  disabled={zipDownloading || pdfLoading || pdfError !== ''}
                  aria-label="Descargar el paquete ZIP del producto"
                >
                  {zipDownloading ? 'Descargando ZIP...' : 'Descargar ZIP'}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => void handleDownload()}
                  disabled={downloading || pdfLoading || pdfError !== ''}
                  aria-label="Descargar el PDF del producto"
                >
                  {downloading ? 'Descargando...' : 'Descargar'}
                </button>
              </div>
              <div className="viewer-body">
                {pdfLoading ? (
                  <p className="viewer-note loading-text">Cargando el PDF…</p>
                ) : pdfError ? (
                  <p className="viewer-note error">{pdfError}</p>
                ) : pdfUrl ? (
                  <iframe className="pdf-frame" src={pdfUrl} title={`Visor PDF de ${title}`} />
                ) : (
                  <p className="viewer-note">El PDF todavía no está disponible.</p>
                )}
              </div>
            </div>
          </section>

          <section className="pane" aria-label="Chat con el agente del producto">
            <ProductChat jobId={job.job_id} api={props.api} onChanged={handleAgentChange} />
          </section>
        </main>
      </div>
    </div>
  )
}