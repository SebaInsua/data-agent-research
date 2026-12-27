// Shared types and helpers for the Productos section (ui-research-product-tabs
// T3/T4/T7). Executor job summaries are listed per conversation via
// GET /executor-jobs?conversation_id=...; the split view renders the PDF from
// GET /executor-jobs/{job_id}/product and talks to the agent through
// POST /executor-jobs/{job_id}/product-chat.

import type { ExecutorJobStatus, ExecutorJobStatusResponse } from './executor-job'

/** The authenticated fetch helper used across the app (App.tsx's `api`). */
export type ApiFn = (path: string, options?: RequestInit) => Promise<Response>

/** Summary shape returned by GET /executor-jobs (ExecutorJobResponse). */
export interface ProductJobSummary {
  job_id: string
  conversation_id: string
  request_json: Record<string, unknown>
  status: ExecutorJobStatus
  current_version: number | null
  created_at: string
  updated_at: string
}

/** A listed job plus its full detail view, fetched when the gate-2 decision needs the artifact id. */
export interface ProductItem {
  job: ProductJobSummary
  detail: ExecutorJobStatusResponse | null
}

/** True while the job is still producing its artifact (not settled). */
export function isProductLive(status: ExecutorJobStatus): boolean {
  return status === 'submitted' || status === 'executing' || status === 'reconciliation_required'
}

/** Card title from the stored brief (concept.title_stem), never fabricated. */
export function productTitle(requestJson: Record<string, unknown>): string {
  const concept = (requestJson.concept ?? {}) as Record<string, unknown>
  const title = typeof concept.title_stem === 'string' ? concept.title_stem.trim() : ''
  return title !== '' ? title : 'Producto'
}

/** Status chip labels for the Productos gallery (T3 mapping). */
export function productStatusLabel(status: ExecutorJobStatus): string {
  switch (status) {
    case 'review_required':
      return 'En revisión'
    case 'approved':
      return 'Aprobado'
    case 'rejected':
      return 'Rechazado'
    case 'failed':
      return 'Fallido'
    case 'cancelled':
      return 'Cancelado'
    default:
      return 'En progreso'
  }
}

// ---------------------------------------------------------------------------
// PDF viewer helpers (T4/S5)
// ---------------------------------------------------------------------------

/** Extracts the download filename from a Content-Disposition header, with a fallback. */
export function pdfFilenameFromDisposition(header: string | null, fallback: string): string {
  const match = /filename="([^"]+)"/i.exec(header ?? '')
  return match && match[1] !== '' ? match[1] : fallback
}

/**
 * Best-effort page count of a PDF by scanning its raw bytes for `/Type /Page`
 * object markers. Returns 0 when the count cannot be determined (e.g. object
 * streams are compressed) — the UI then degrades to a neutral label instead of
 * inventing a number.
 */
export async function countPdfPages(blob: Blob): Promise<number> {
  try {
    const buffer = await blob.arrayBuffer()
    const text = new TextDecoder('latin1').decode(buffer)
    const matches = text.match(/\/Type\s*\/Page\b/g)
    return matches ? matches.length : 0
  } catch {
    return 0
  }
}

/**
 * Turns a blob response into a browser download via an anchor click.
 * Returns the filename taken from Content-Disposition, with a fallback.
 */
function saveBlobAsFile(response: Response, fallbackFilename: string): Promise<string> {
  return response.blob().then(blob => {
    const filename = pdfFilenameFromDisposition(response.headers.get('Content-Disposition'), fallbackFilename)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = filename
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
    return filename
  })
}

/**
 * Downloads the product PDF as a blob via an anchor click. Returns the filename.
 * Throws on non-2xx responses (the caller surfaces the error honestly).
 */
export async function downloadProductPdf(api: ApiFn, jobId: string, fallbackFilename: string): Promise<string> {
  const response = await api(`/executor-jobs/${jobId}/product`)
  return saveBlobAsFile(response, fallbackFilename)
}

/**
 * Downloads the product bundle (ZIP with the PDF, images and bonuses) via an
 * anchor click. Returns the filename. Throws on non-2xx responses.
 */
export async function downloadProductBundle(api: ApiFn, jobId: string, fallbackFilename: string): Promise<string> {
  const response = await api(`/executor-jobs/${jobId}/product-bundle`)
  return saveBlobAsFile(response, fallbackFilename)
}

// ---------------------------------------------------------------------------
// Bundle preview (spec S5)
// ---------------------------------------------------------------------------

/** Preview kind of a bundle file, mirroring the backend manifest. */
export type BundleFileKind = 'pdf' | 'image' | 'text'

/** One file inside the product bundle (GET .../product-bundle-files). */
export interface BundleFile {
  path: string
  kind: BundleFileKind
  size: number
}

/** Lists the bundle files (authenticated). Throws on non-2xx responses. */
export async function fetchBundleFiles(api: ApiFn, jobId: string): Promise<BundleFile[]> {
  const response = await api(`/executor-jobs/${jobId}/product-bundle-files`)
  if (!response.ok) throw new Error('No se pudieron listar los archivos del paquete.')
  const manifest = (await response.json()) as { files: BundleFile[] }
  return manifest.files
}

/** Loads one bundle file as a blob (authenticated). Throws on non-2xx responses. */
export async function fetchBundleFileBlob(api: ApiFn, jobId: string, path: string): Promise<Blob> {
  const response = await api(`/executor-jobs/${jobId}/product-bundle-file?path=${encodeURIComponent(path)}`)
  if (!response.ok) throw new Error(`No se pudo cargar ${path}.`)
  return response.blob()
}

/** Human-readable size for the preview cards (KB below 1 MB, else MB). */
export function formatBundleSize(size: number): string {
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

// ---------------------------------------------------------------------------
// Product chat (T7)
// ---------------------------------------------------------------------------

/** Response shape of POST /executor-jobs/{job_id}/product-chat. */
export interface ProductChatResponse {
  reply: string
  changed: boolean
  version: number
}