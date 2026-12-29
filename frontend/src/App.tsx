import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, FormEvent } from 'react'
import './App.css'
import { API_URL, getErrorMessage } from './api'
import type {
  AuthToken,
  Conversation,
  ConversationDetail,
  Folder,
  JobResult,
  Message,
  TrashedConversation,
  UploadedFile,
} from './types'
import type { ResearchJobPollResult, ResearchJobStatusResponse } from './research-job'
import { pollResearchJobStatus, TERMINAL_STATUSES, validateComplementMaterial } from './research-job'
import type { ExecutorBriefForm, ExecutorJobPollResult } from './executor-job'
import {
  EMPTY_EXECUTOR_BRIEF_FORM,
  EXECUTOR_TERMINAL_STATUSES,
  buildExecutorBrief,
  pollExecutorJobStatus,
} from './executor-job'
import { buildBriefFromNiche, buildBriefFromReport } from './executor-brief-from-research'
import { exportConversationAsMarkdown } from './export'
import { Sidebar } from './components/Sidebar'
import type { ResearchType } from './components/ResearchDrawer'
import { ResearchDrawer, NICHE_DISCOVERY_MARKET, NICHE_DISCOVERY_OBJECTIVE, NICHE_DISCOVERY_GEOGRAPHY } from './components/ResearchDrawer'
import { ExecutorDrawer } from './components/ExecutorDrawer'
import { ChatView } from './components/ChatView'
import { ProductsTab } from './components/ProductsTab'

// Storage key kept from the previous build so existing sessions survive the redesign.
const TOKEN_STORAGE_KEY = 'officeflow_token'

function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_STORAGE_KEY))
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login')
  const [authLoading, setAuthLoading] = useState(false)
  const [messages, setMessages] = useState<Message[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [folders, setFolders] = useState<Folder[]>([])
  const [trash, setTrash] = useState<TrashedConversation[]>([])
  const [trashOpen, setTrashOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [selectedFiles, setSelectedFiles] = useState<UploadedFile[]>([])
  const [uploading, setUploading] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [pendingJob, setPendingJob] = useState<JobResult | null>(null)
  const [latestJob, setLatestJob] = useState<JobResult | null>(null)
  const [error, setError] = useState('')
  const [backendOnline, setBackendOnline] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [researchDrawerOpen, setResearchDrawerOpen] = useState(false)
  const [badgeConversations, setBadgeConversations] = useState<Set<string>>(new Set())
  const [activeResearchJobId, setActiveResearchJobId] = useState<string | null>(null)
  const [researchJobStatus, setResearchJobStatus] = useState<ResearchJobPollResult | null>(null)
  const [researchPollError, setResearchPollError] = useState<string | null>(null)
  const [researchCancelling, setResearchCancelling] = useState(false)
  // Research human-in-the-loop (S1): pasted material for a needs_clarification job.
  const [complementMaterial, setComplementMaterial] = useState('')
  const [complementSubmitting, setComplementSubmitting] = useState(false)
  const [complementError, setComplementError] = useState<string | null>(null)
  // Guards the one-time auto-open of the drawer when the active job settles into
  // needs_clarification, so the resource_request is visible without the user
  // having to find it, and the drawer is not reopened after being closed.
  const researchClarificationPromptedRef = useRef(false)
  const [researchMarket, setResearchMarket] = useState('')
  const [researchTargetSegment, setResearchTargetSegment] = useState('')
  const [researchObjective, setResearchObjective] = useState('')
  const [researchGeography, setResearchGeography] = useState('')
  const [previousResearchJobId, setPreviousResearchJobId] = useState<string | null>(null)
  const [researchType, setResearchType] = useState<ResearchType>('market_validation')
  // Top tabs (S6): «Investigaciones» keeps the sidebar + research chat; «Productos»
  // holds the executor products out of the chat (S2/D1).
  const [activeTab, setActiveTab] = useState<'research' | 'products'>('research')
  // Bumped when a new executor job is submitted so the Productos gallery refreshes.
  const [productsRefreshKey, setProductsRefreshKey] = useState(0)
  // Local map of research jobs this client knows about (job id → conversation id),
  // used to drive the sidebar badge for conversations with an active job.
  const researchJobsRef = useRef<Map<string, string>>(new Map())

  // Executor state (F3): mirrors the research block. The executor drawer is the
  // executor's home for the brief form and live job view; the gate-2 decision
  // lives in the «Productos» tab (D1), not in the drawer or the chat.
  const [executorDrawerOpen, setExecutorDrawerOpen] = useState(false)
  const [activeExecutorJobId, setActiveExecutorJobId] = useState<string | null>(null)
  const [executorJobStatus, setExecutorJobStatus] = useState<ExecutorJobPollResult | null>(null)
  const [executorPollError, setExecutorPollError] = useState<string | null>(null)
  const [executorBriefForm, setExecutorBriefForm] = useState<ExecutorBriefForm>(EMPTY_EXECUTOR_BRIEF_FORM)
  // Local map of executor jobs this client knows about (job id → conversation id),
  // used to drive the sidebar badge for conversations with an active executor job.
  const executorJobsRef = useRef<Map<string, string>>(new Map())

  async function api(path: string, options: RequestInit = {}) {
    const headers = new Headers(options.headers)
    if (token) headers.set('Authorization', `Bearer ${token}`)
    if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
    const response = await fetch(`${API_URL}${path}`, { ...options, headers })
    if (response.status === 401) {
      logout()
      throw new Error('La sesión expiró. Iniciá sesión nuevamente.')
    }
    if (!response.ok) {
      let data: unknown = {}
      try { data = await response.json() } catch { /* respuesta sin JSON */ }
      throw new Error(getErrorMessage(data, `Error en la solicitud (${response.status}).`))
    }
    return response
  }

  function logout() {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
    setToken(null)
    clearChatState()
    setConversations([]); setFolders([]); setTrash([]); setTrashOpen(false); setSearchQuery('')
    setConversationId(null); setPendingJob(null); setLatestJob(null)
    setBadgeConversations(new Set()); researchJobsRef.current.clear()
    clearResearchState()
    executorJobsRef.current.clear()
    clearExecutorState()
    setExecutorBriefForm(EMPTY_EXECUTOR_BRIEF_FORM)
  }

  function clearChatState() {
    setMessages([]); setInput(''); setSelectedFiles([]); setPendingJob(null); setLatestJob(null); setError('')
  }

  function clearResearchState() {
    setActiveResearchJobId(null); setResearchJobStatus(null); setResearchPollError(null); setPreviousResearchJobId(null)
    setComplementMaterial(''); setComplementError(null)
    researchClarificationPromptedRef.current = false
  }

  function clearExecutorState() {
    setActiveExecutorJobId(null); setExecutorJobStatus(null); setExecutorPollError(null)
  }

  async function authenticate(event: FormEvent) {
    event.preventDefault(); setAuthLoading(true); setError('')
    try {
      if (authMode === 'register') {
        await fetch(`${API_URL}/auth/register`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password }),
        }).then(async response => {
          if (!response.ok) { const data = await response.json(); throw new Error(getErrorMessage(data, 'No se pudo crear la cuenta.')) }
        })
      }
      const response = await fetch(`${API_URL}/auth/login`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      })
      const data: AuthToken = await response.json()
      if (!response.ok) throw new Error(getErrorMessage(data, 'No se pudo iniciar sesión.'))
      localStorage.setItem(TOKEN_STORAGE_KEY, data.access_token); setToken(data.access_token)
    } catch (err) { setError(err instanceof Error ? err.message : 'Error de autenticación.') }
    finally { setAuthLoading(false) }
  }

  async function loadConversations() {
    const response = await api('/conversations')
    setConversations(await response.json())
  }

  async function loadFolders() {
    const response = await api('/folders')
    setFolders(await response.json())
  }

  async function loadTrash() {
    const response = await api('/conversations/trash')
    setTrash(await response.json())
  }

  async function selectConversation(id: string) {
    if (loading || loadingHistory) return
    setConversationId(id); clearChatState(); setLoadingHistory(true)
    setMobileNavOpen(false)
    clearResearchState()
    clearExecutorState()
    setExecutorBriefForm(EMPTY_EXECUTOR_BRIEF_FORM)
    try {
      const response = await api(`/conversations/${id}/messages`)
      const data: ConversationDetail = await response.json()
      setMessages(data.messages.map(message => ({ id: message.id, role: message.role === 'user' ? 'user' : 'assistant', content: message.content })))
      await restoreLatestResearch(id)
      await restoreLatestExecutor(id)
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo recuperar el historial.') }
    finally { setLoadingHistory(false) }
  }

  async function restoreLatestResearch(targetConversationId: string) {
    try {
      const response = await api(`/research-jobs?conversation_id=${targetConversationId}`)
      const jobs = await response.json()
      if (Array.isArray(jobs) && jobs.length > 0) {
        setActiveResearchJobId(jobs[0].job_id)
        researchJobsRef.current.set(jobs[0].job_id, targetConversationId)
        const running = !(TERMINAL_STATUSES as readonly string[]).includes(jobs[0].status)
        setBadgeConversations(previous => {
          const next = new Set(previous)
          if (running) next.add(targetConversationId)
          else next.delete(targetConversationId)
          return next
        })
      }
    } catch { /* Re-display is best-effort: the conversation stays usable without it. */ }
  }

  function isExecutorTerminalStatus(status: string): boolean {
    return (EXECUTOR_TERMINAL_STATUSES as readonly string[]).includes(status)
  }

  async function restoreLatestExecutor(targetConversationId: string) {
    try {
      const response = await api(`/executor-jobs?conversation_id=${targetConversationId}`)
      const jobs = await response.json()
      if (Array.isArray(jobs) && jobs.length > 0) {
        setActiveExecutorJobId(jobs[0].job_id)
        executorJobsRef.current.set(jobs[0].job_id, targetConversationId)
        // Additive badge: only flag a running executor job; never clear one the
        // research flow may still own for the same conversation.
        const running = !(EXECUTOR_TERMINAL_STATUSES as readonly string[]).includes(jobs[0].status)
        if (running) {
          setBadgeConversations(previous => new Set(previous).add(targetConversationId))
        }
      }
    } catch { /* Re-display is best-effort: the conversation stays usable without it. */ }
  }

  useEffect(() => {
    if (!token) return
    // Initial load on login / session restore. State updates happen only in
    // async continuations (after awaits or in promise callbacks), never in the
    // synchronous effect body.
    void (async () => {
      try {
        await loadConversations()
      } catch (err) {
        setError(err instanceof Error ? err.message : 'No se pudieron cargar las conversaciones.')
      }
      try {
        await loadFolders()
      } catch { /* folders are optional UI chrome */ }
    })()
    fetch(`${API_URL}/health`)
      .then(response => setBackendOnline(response.ok))
      .catch(() => setBackendOnline(false))
    // Loaders/api are recreated each render; keying on the token only is the
    // intended behavior (load once per session).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  function isTerminalStatus(status: string): boolean {
    return (TERMINAL_STATUSES as readonly string[]).includes(status)
  }

  useEffect(() => {
    if (!activeResearchJobId) return
    const jobId = activeResearchJobId

    const controller = new AbortController()

    async function startPolling() {
      try {
        const result = await pollResearchJobStatus(
          jobId,
          // Pass the abort signal through so an in-flight fetch is cancelled on abort.
          (id: string, signal?: AbortSignal) => api(`/research-jobs/${id}`, { signal }),
          { signal: controller.signal }
        )
        // Never let a stale poll land after the controller aborted.
        if (controller.signal.aborted) return
        setResearchJobStatus(result)
        if (isTerminalStatus(result.status)) {
          const conversationIdOfJob = researchJobsRef.current.get(jobId)
          if (conversationIdOfJob) {
            setBadgeConversations(previous => {
              const next = new Set(previous)
              next.delete(conversationIdOfJob)
              return next
            })
          }
        }
        // Research human-in-the-loop S1: a job settling into needs_clarification
        // pauses for user material; open the drawer once per pause (the ref keeps
        // it closed until the job asks again, e.g. after a complement that still
        // finds gaps).
        if (result.status === 'needs_clarification') {
          if (!researchClarificationPromptedRef.current) {
            researchClarificationPromptedRef.current = true
            setComplementError(null)
            setResearchDrawerOpen(true)
          }
        } else {
          researchClarificationPromptedRef.current = false
        }
      } catch (err) {
        if (controller.signal.aborted) return
        if (err instanceof Error && err.message !== 'polling aborted') {
          setResearchPollError(err.message)
        }
      }
    }

    startPolling()

    return () => controller.abort()
    // api/isTerminalStatus are recreated each render; depending on them would
    // abort and restart polling on every keystroke. Key on the job id only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeResearchJobId])

  async function cancelResearchJob() {
    const jobId = activeResearchJobId
    if (!jobId || researchCancelling) return
    setResearchCancelling(true)
    try {
      await api(`/research-jobs/${jobId}/cancel`, { method: 'POST' })
      const response = await api(`/research-jobs/${jobId}`)
      const result = await response.json()
      setResearchJobStatus(result)
      const conversationIdOfJob = researchJobsRef.current.get(jobId)
      if (conversationIdOfJob) {
        setBadgeConversations(previous => {
          const next = new Set(previous)
          next.delete(conversationIdOfJob)
          return next
        })
      }
    } catch (err) {
      setResearchPollError(err instanceof Error ? err.message : 'No se pudo cancelar la investigación.')
    } finally {
      setResearchCancelling(false)
    }
  }

  /**
   * Submits the pasted material for a needs_clarification job (S1): POST
   * /research-jobs/{job_id}/complement with CAS on the observed status. On
   * success the drawer returns to the researching view; the existing poller
   * keeps driving updates and the regenerated report.
   */
  async function submitComplement(event?: FormEvent) {
    event?.preventDefault()
    const jobId = activeResearchJobId
    if (!jobId || complementSubmitting) return
    const validationError = validateComplementMaterial(complementMaterial)
    if (validationError) { setComplementError(validationError); return }
    setComplementSubmitting(true); setComplementError(null)
    try {
      const response = await api(`/research-jobs/${jobId}/complement`, {
        method: 'POST',
        body: JSON.stringify({
          material: complementMaterial.trim(),
          current_status: researchJobStatus?.status ?? 'needs_clarification',
        }),
      })
      const data = await response.json()
      // The complement response carries the advanced job state (CAS
      // needs_clarification -> researching); fold it into the live status so the
      // drawer returns to the researching view without waiting for the next poll
      // tick. The running poller keeps driving updates from there.
      setResearchJobStatus(previous => previous
        ? { ...previous, status: data.status, current_version: data.current_version, updated_at: data.updated_at }
        : previous)
      // Clear the form only once the submission succeeded; on failure the user's
      // pasted material must survive so they can retry (advisory R2-002).
      setComplementMaterial('')
      researchClarificationPromptedRef.current = false
    } catch (err) {
      setComplementError(err instanceof Error ? err.message : 'No se pudo enviar el material.')
    } finally {
      setComplementSubmitting(false)
    }
  }

  useEffect(() => {
    if (!activeExecutorJobId) return
    const jobId = activeExecutorJobId

    const controller = new AbortController()

    async function startPolling() {
      try {
        const result = await pollExecutorJobStatus(
          jobId,
          // Pass the abort signal through so an in-flight fetch is cancelled on abort.
          (id: string, signal?: AbortSignal) => api(`/executor-jobs/${id}`, { signal }),
          { signal: controller.signal }
        )
        // Never let a stale poll land after the controller aborted.
        if (controller.signal.aborted) return
        setExecutorJobStatus(result)
        if (isExecutorTerminalStatus(result.status)) {
          const conversationIdOfJob = executorJobsRef.current.get(jobId)
          if (conversationIdOfJob) {
            setBadgeConversations(previous => {
              const next = new Set(previous)
              next.delete(conversationIdOfJob)
              return next
            })
          }
        }
      } catch (err) {
        if (controller.signal.aborted) return
        if (err instanceof Error && err.message !== 'polling aborted') {
          setExecutorPollError(err.message)
        }
      }
    }

    startPolling()

    return () => controller.abort()
    // api/isExecutorTerminalStatus are recreated each render; key on the job id only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeExecutorJobId])

  async function uploadFiles(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? [])
    if (!files.length) return
    setUploading(true); setError('')
    try {
      const uploaded: UploadedFile[] = []
      for (const file of files) {
        const form = new FormData(); form.append('file', file)
        const response = await api('/files/upload', { method: 'POST', body: form })
        const data = await response.json()
        uploaded.push({ file_id: data.file_id, filename: data.filename, extension: data.extension, size: data.size })
      }
      setSelectedFiles(previous => [...previous, ...uploaded])
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudieron subir los archivos.') }
    finally { setUploading(false); event.target.value = '' }
  }

  function renderJobResult(job: JobResult): string {
    if (job.status === 'rejected') return `No pude preparar un plan para esta solicitud.\n\n${job.issues.join('\n')}`
    if (job.status === 'needs_clarification') return `Necesito una aclaración:\n${job.questions.map(question => `• ${question}`).join('\n')}`
    if (job.status === 'plan_ready') return `Preparé un plan con ${job.plan.length} operación(es). Revisá los detalles a continuación.`
    return 'Estoy procesando tu solicitud.'
  }

  function addJobMessage(job: JobResult) {
    setLatestJob(job)
    setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'assistant', content: renderJobResult(job) }])
    setPendingJob(job.status === 'needs_clarification' ? job : null)
  }

  async function sendMessage() {
    const message = input.trim()
    if (!message || loading || loadingHistory || uploading) return
    if (pendingJob) { await respondToClarification(); return }
    const id = conversationId ?? crypto.randomUUID()
    setConversationId(id)
    setError(''); setInput(''); setLoading(true)
    setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'user', content: message }])
    try {
      if (selectedFiles.length > 0) {
        // Task mode (opt-in): with files attached the message becomes a CSV/XLSX job.
        const response = await api('/jobs', { method: 'POST', body: JSON.stringify({
          conversation_id: id, instructions: message, file_ids: selectedFiles.map(file => file.file_id),
        }) })
        const job: JobResult = await response.json()
        addJobMessage(job)
        setSelectedFiles([])
      } else {
        // Chat mode: Q&A through /chat. The backend persists both messages,
        // runs the agent graph, and auto-titles a new conversation (message[:60]).
        const response = await api('/chat', { method: 'POST', body: JSON.stringify({ thread_id: id, message }) })
        const data: { response: string } = await response.json()
        setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'assistant', content: data.response }])
      }
      // Reload so auto-titles and message_count show up.
      await loadConversations()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo enviar el mensaje.')
    } finally { setLoading(false) }
  }

  function deepenResearch(job: ResearchJobStatusResponse) {
    const request = (job.request_json ?? {}) as Record<string, unknown>
    setResearchMarket(typeof request.market === 'string' ? request.market : '')
    setResearchTargetSegment(typeof request.target_segment === 'string' ? request.target_segment : '')
    setResearchObjective(typeof request.objective === 'string' ? request.objective : '')
    setResearchGeography(typeof request.geography === 'string' ? request.geography : '')
    setResearchType(request.research_type === 'niche_discovery' ? 'niche_discovery' : 'market_validation')
    setPreviousResearchJobId(job.job_id)
    setError('')
    setResearchDrawerOpen(true)
  }

  async function submitResearch(event?: FormEvent) {
    event?.preventDefault()
    // Niche discovery has fixed inputs: the market/objective/geography are
    // constants (the market is what the research returns); only the target
    // segment stays user-editable.
    const isNicheDiscovery = researchType === 'niche_discovery'
    const market = isNicheDiscovery ? NICHE_DISCOVERY_MARKET : researchMarket.trim()
    const targetSegment = researchTargetSegment.trim()
    const objective = isNicheDiscovery ? NICHE_DISCOVERY_OBJECTIVE : researchObjective.trim()
    const geography = isNicheDiscovery ? NICHE_DISCOVERY_GEOGRAPHY : (researchGeography.trim() || null)
    if (!targetSegment || (!isNicheDiscovery && (!market || !objective))) { setError('Por favor completá los campos obligatorios.'); return }
    setLoading(true); setError('')
    try {
      let targetConversationId = conversationId
      if (!targetConversationId) {
        targetConversationId = await createConversation(`Investigación: ${market}`)
        setConversationId(targetConversationId)
      }
      const response = await api('/research-jobs', { method: 'POST', body: JSON.stringify({
        conversation_id: targetConversationId, market, target_segment: targetSegment, objective,
        geography, language: 'es', max_results_per_query: 5,
        research_type: researchType,
        ...(previousResearchJobId ? { previous_job_id: previousResearchJobId } : {}),
      }) })
      const data = await response.json()
      // Clear the form only once the submission succeeded; on failure the
      // user's input must survive so they can retry (advisory R2-002).
      setResearchMarket(''); setResearchTargetSegment(''); setResearchObjective(''); setResearchGeography(''); setResearchType('market_validation')
      setResearchJobStatus(null); setResearchPollError(null)
      setActiveResearchJobId(data.job_id)
      setPreviousResearchJobId(null)
      researchJobsRef.current.set(data.job_id, targetConversationId)
      setBadgeConversations(previous => new Set(previous).add(targetConversationId))
      setResearchDrawerOpen(false)
      await loadConversations().catch(() => {})
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo registrar la investigación.')
    } finally { setLoading(false) }
  }

  function onExecutorBriefChange(field: keyof ExecutorBriefForm, value: string) {
    setExecutorBriefForm(previous => ({ ...previous, [field]: value }))
  }

  /** Pre-fill the brief form from the research artifact (deterministic mapping) and open the drawer. */
  function startExecutorFromResearch(nicheIndex: number | null) {
    const report = researchJobStatus?.result?.report_jsonb
    if (!report) return
    setExecutorBriefForm(nicheIndex === null ? buildBriefFromReport(report) : buildBriefFromNiche(report, nicheIndex))
    setExecutorDrawerOpen(true)
  }

  async function submitExecutor(event?: FormEvent) {
    event?.preventDefault()
    const titleStem = executorBriefForm.titleStem.trim()
    if (!titleStem) { setError('Por favor completá el título del producto.'); return }
    setLoading(true); setError('')
    try {
      let targetConversationId = conversationId
      if (!targetConversationId) {
        targetConversationId = await createConversation(`Ejecutor: ${titleStem}`)
        setConversationId(targetConversationId)
      }
      const response = await api('/executor-jobs', {
        method: 'POST',
        body: JSON.stringify({
          conversation_id: targetConversationId,
          executor_brief: buildExecutorBrief(executorBriefForm),
        }),
      })
      const data = await response.json()
      // Clear the form only once the submission succeeded; on failure the user's
      // input must survive so they can retry.
      setExecutorBriefForm(EMPTY_EXECUTOR_BRIEF_FORM)
      setExecutorJobStatus(null); setExecutorPollError(null)
      setActiveExecutorJobId(data.job_id)
      executorJobsRef.current.set(data.job_id, targetConversationId)
      setBadgeConversations(previous => new Set(previous).add(targetConversationId))
      setExecutorDrawerOpen(false)
      // The product lives in the «Productos» tab: refresh the gallery too.
      setProductsRefreshKey(previous => previous + 1)
      await loadConversations().catch(() => {})
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo registrar el trabajo del ejecutor.')
    } finally { setLoading(false) }
  }

  function createConversation(title: string): Promise<string> {
    return api('/conversations', { method: 'POST', body: JSON.stringify({ title }) }).then(r => r.json()).then(d => d.id)
  }

  async function respondToClarification() {
    const responseText = input.trim()
    if (!pendingJob || !pendingJob.intervention_id || !responseText || loading) return
    setLoading(true); setError(''); setInput('')
    setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'user', content: responseText }])
    try {
      const response = await api(`/jobs/${pendingJob.job_id}/interventions/${pendingJob.intervention_id}/respond`, {
        method: 'POST', body: JSON.stringify({ response: responseText }),
      })
      const job: JobResult = await response.json()
      addJobMessage(job)
      await loadConversations()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo responder la aclaración.') }
    finally { setLoading(false) }
  }

  function newConversation() {
    if (loading || loadingHistory) return
    setConversationId(null); clearChatState(); setMobileNavOpen(false)
    // Clear research and executor state too, mirroring selectConversation: an active
    // job would otherwise keep polling and leave its status panel on the fresh chat.
    clearResearchState()
    clearExecutorState()
    setExecutorBriefForm(EMPTY_EXECUTOR_BRIEF_FORM)
  }

  function toggleSidebar() {
    if (window.matchMedia('(max-width: 900px)').matches) setMobileNavOpen(previous => !previous)
    else setSidebarCollapsed(previous => !previous)
  }

  function exportCurrentConversation() {
    if (messages.length === 0) return
    const title = conversations.find(conversation => conversation.id === conversationId)?.title ?? 'Conversación'
    exportConversationAsMarkdown(title, messages)
  }

  // --- Folder actions (S2) ---
  async function handleCreateFolder(name: string) {
    const trimmed = name.trim()
    if (!trimmed) return
    try {
      await api('/folders', { method: 'POST', body: JSON.stringify({ name: trimmed }) })
      await loadFolders()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo crear la carpeta.') }
  }

  async function handleRenameFolder(folderId: string, name: string) {
    const trimmed = name.trim()
    if (!trimmed) return
    try {
      await api(`/folders/${folderId}`, { method: 'PATCH', body: JSON.stringify({ name: trimmed }) })
      await loadFolders()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo renombrar la carpeta.') }
  }

  async function handleDeleteFolder(folderId: string) {
    try {
      await api(`/folders/${folderId}`, { method: 'DELETE' })
      await Promise.all([loadFolders(), loadConversations()])
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo eliminar la carpeta.') }
  }

  // --- Conversation lifecycle (S2/S3/S6) ---
  async function handleRenameConversation(id: string, title: string) {
    const trimmed = title.trim()
    if (!trimmed) return
    try {
      await api(`/conversations/${id}`, { method: 'PATCH', body: JSON.stringify({ title: trimmed }) })
      await loadConversations()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo renombrar la conversación.') }
  }

  async function handleMoveConversation(id: string, folderId: string | null) {
    try {
      // Explicit null means "sin carpeta"; the backend distinguishes it via model_fields_set.
      await api(`/conversations/${id}`, { method: 'PATCH', body: JSON.stringify({ folder_id: folderId }) })
      await loadConversations()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo mover la conversación.') }
  }

  async function handleDeleteConversation(id: string) {
    try {
      await api(`/conversations/${id}`, { method: 'DELETE' })
      if (conversationId === id) { setConversationId(null); clearChatState(); clearResearchState(); clearExecutorState() }
      await loadConversations()
      if (trashOpen) await loadTrash()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo eliminar la conversación.') }
  }

  async function handleRestoreConversation(id: string) {
    try {
      await api(`/conversations/${id}/restore`, { method: 'POST' })
      await Promise.all([loadConversations(), loadTrash()])
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo restaurar la conversación.') }
  }

  async function handlePermanentDeleteConversation(id: string) {
    try {
      await api(`/conversations/${id}/permanent`, { method: 'DELETE' })
      if (conversationId === id) { setConversationId(null); clearChatState(); clearResearchState(); clearExecutorState() }
      await loadTrash()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo eliminar la conversación definitivamente.') }
  }

  async function handleEmptyTrash() {
    try {
      await api('/conversations/trash/empty', { method: 'POST' })
      await loadTrash()
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo vaciar la papelera.') }
  }

  function toggleTrash() {
    const next = !trashOpen
    setTrashOpen(next)
    if (next) loadTrash().catch(err => setError(err.message))
  }

  if (!token) return (
    <main className="auth-screen"><form className="auth-card" onSubmit={authenticate}>
      <h1>ResearchFlow AI</h1><p>{authMode === 'login' ? 'Ingresá a tu cuenta' : 'Creá tu cuenta'}</p>
      <label>Email<input type="email" value={email} onChange={e => setEmail(e.target.value)} required /></label>
      <label>Contraseña<input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={8} required /></label>
      {error && <div className="error-message">{error}</div>}
      <button type="submit" disabled={authLoading}>{authLoading ? 'Procesando...' : authMode === 'login' ? 'Iniciar sesión' : 'Registrarme'}</button>
      <button type="button" className="text-button" onClick={() => { setAuthMode(authMode === 'login' ? 'register' : 'login'); setError('') }}>
        {authMode === 'login' ? '¿No tenés cuenta? Registrate' : 'Ya tengo cuenta. Iniciar sesión'}
      </button>
    </form></main>
  )

  const activeConversation = conversations.find(conversation => conversation.id === conversationId)

  return (
    <div className="app-shell">
      <header className="topbar">
        <span className="brand">
          <span className="dot" aria-hidden="true" />
          ResearchFlow AI
        </span>
        <nav className="tabs" aria-label="Secciones">
          <button
            type="button"
            aria-selected={activeTab === 'research'}
            onClick={() => setActiveTab('research')}
          >
            Investigaciones
          </button>
          <button
            type="button"
            aria-selected={activeTab === 'products'}
            onClick={() => setActiveTab('products')}
          >
            Productos
          </button>
        </nav>
      </header>
      <div className={`app ${sidebarCollapsed ? 'sidebar-collapsed' : ''} ${mobileNavOpen ? 'mobile-nav-open' : ''}`}>
        {mobileNavOpen && <div className="nav-backdrop" onClick={() => setMobileNavOpen(false)} />}
        {activeTab === 'research' ? (
          <>
      <Sidebar
        conversations={conversations}
        folders={folders}
        trash={trash}
        activeConversationId={conversationId}
        badgeConversations={badgeConversations}
        searchQuery={searchQuery}
        trashOpen={trashOpen}
        disabled={loading || loadingHistory}
        onSearchChange={setSearchQuery}
        onSelectConversation={selectConversation}
        onNewConversation={newConversation}
        onToggleTrash={toggleTrash}
        onCreateFolder={handleCreateFolder}
        onRenameFolder={handleRenameFolder}
        onDeleteFolder={handleDeleteFolder}
        onRenameConversation={handleRenameConversation}
        onMoveConversation={handleMoveConversation}
        onDeleteConversation={handleDeleteConversation}
        onRestoreConversation={handleRestoreConversation}
        onPermanentDeleteConversation={handlePermanentDeleteConversation}
        onEmptyTrash={handleEmptyTrash}
        onLogout={logout}
      />
      <ChatView
        conversationTitle={activeConversation?.title ?? 'Nueva conversación'}
        messages={messages}
        loadingHistory={loadingHistory}
        loading={loading}
        uploading={uploading}
        pendingJob={pendingJob}
        latestJob={latestJob}
        error={error}
        activeResearchJobId={activeResearchJobId}
        researchJobStatus={researchJobStatus}
        researchPollError={researchPollError}
        onCancelResearch={cancelResearchJob}
        researchCancelling={researchCancelling}
        activeExecutorJobId={activeExecutorJobId}
        executorJobStatus={executorJobStatus}
        backendOnline={backendOnline}
        input={input}
        selectedFiles={selectedFiles}
        onInputChange={setInput}
        onSend={sendMessage}
        onRespondClarification={respondToClarification}
        onUploadFiles={uploadFiles}
        onRemoveFile={fileId => setSelectedFiles(items => items.filter(item => item.file_id !== fileId))}
        onDeepen={deepenResearch}
        onOpenResearch={() => setResearchDrawerOpen(true)}
        onOpenExecutor={() => setExecutorDrawerOpen(true)}
        onRunExecutorFromResearch={startExecutorFromResearch}
        onExport={exportCurrentConversation}
        onToggleSidebar={toggleSidebar}
      />
          </>
        ) : (
          <ProductsTab
            conversations={conversations}
            api={api}
            refreshKey={productsRefreshKey}
          />
        )}
      <ResearchDrawer
        open={researchDrawerOpen}
        loading={loading}
        researchType={researchType}
        researchMarket={researchMarket}
        researchTargetSegment={researchTargetSegment}
        researchObjective={researchObjective}
        researchGeography={researchGeography}
        previousResearchJobId={previousResearchJobId}
        onClose={() => setResearchDrawerOpen(false)}
        onChangeType={setResearchType}
        onChangeMarket={setResearchMarket}
        onChangeTargetSegment={setResearchTargetSegment}
        onChangeObjective={setResearchObjective}
        onChangeGeography={setResearchGeography}
        onSubmit={submitResearch}
        jobStatus={researchJobStatus}
        complementMaterial={complementMaterial}
        complementSubmitting={complementSubmitting}
        complementError={complementError}
        onChangeComplementMaterial={value => {
          setComplementMaterial(value)
          if (complementError) setComplementError(null)
        }}
        onSubmitComplement={submitComplement}
      />
      <ExecutorDrawer
        open={executorDrawerOpen}
        loading={loading}
        brief={executorBriefForm}
        onBriefChange={onExecutorBriefChange}
        onSubmitBrief={submitExecutor}
        activeExecutorJobId={activeExecutorJobId}
        executorJobStatus={executorJobStatus}
        executorPollError={executorPollError}
        onClose={() => setExecutorDrawerOpen(false)}
      />
      </div>
    </div>
  )
}

export default App
