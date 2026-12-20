import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, FormEvent } from 'react'
import './App.css'
import type { ResearchJobPollResult, ResearchJobStatusResponse } from './research-job'
import { pollResearchJobStatus, TERMINAL_STATUSES } from './research-job'
import { ResearchReportView } from './research-report'

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

type Role = 'user' | 'assistant'
interface Message { id: string; role: Role; content: string }
interface Conversation { id: string; title: string; created_at: string; updated_at: string }
interface ConversationDetail { conversation: Conversation; messages: Array<{ id: string; role: string; content: string }> }
interface UploadedFile { file_id: string; filename: string; extension: string; size: number }
interface PlanOperation { operation: string; file_id: string; target: string; parameters: Record<string, unknown>; description: string }
interface JobResult {
  job_id: string; conversation_id: string; thread_id: string
  status: 'processing' | 'needs_clarification' | 'plan_ready' | 'rejected'
  plan: PlanOperation[]; expected_validations: string[]; questions: string[]; issues: string[]
  intervention_id: string | null; intervention_type: string | null; intervention_status: string | null
}
interface AuthToken { access_token: string; token_type: string }

function friendlyValidationMessage(detail: any[]): string {
  const messages: string[] = []
  for (const item of detail) {
    const msg = typeof item?.msg === 'string' ? item.msg : ''
    if (!msg) continue
    if (/List should have at least 1 item/i.test(msg)) messages.push('El campo obligatorio no puede quedar vacío (falta adjuntar archivos o completar el campo requerido).')
    else if (/String should have at most/i.test(msg)) messages.push('Un campo supera el máximo de caracteres permitido.')
    else if (/String should have at least/i.test(msg)) messages.push('Un campo es demasiado corto.')
    else if (/valid email/i.test(msg)) messages.push('El email no es válido.')
    else if (/Field required/i.test(msg)) messages.push('Falta completar un campo obligatorio.')
    else messages.push('Los datos enviados no son válidos.')
  }
  return messages.length > 0 ? [...new Set(messages)].join(' ') : 'Los datos enviados no son válidos.'
}

function getErrorMessage(data: any, fallback: string): string {
  if (typeof data?.detail === 'string') return data.detail
  if (Array.isArray(data?.detail)) return friendlyValidationMessage(data.detail)
  if (typeof data?.message === 'string') return data.message
  return fallback
}

function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('officeflow_token'))
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login')
  const [authLoading, setAuthLoading] = useState(false)
  const [messages, setMessages] = useState<Message[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [selectedFiles, setSelectedFiles] = useState<UploadedFile[]>([])
  const [uploading, setUploading] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [pendingJob, setPendingJob] = useState<JobResult | null>(null)
  const [latestJob, setLatestJob] = useState<JobResult | null>(null)
  const [error, setError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)
  const [activeResearchJobId, setActiveResearchJobId] = useState<string | null>(null)
  const [researchJobStatus, setResearchJobStatus] = useState<ResearchJobPollResult | null>(null)
  const [researchPollError, setResearchPollError] = useState<string | null>(null)
  const [researchMarket, setResearchMarket] = useState('')
  const [researchTargetSegment, setResearchTargetSegment] = useState('')
  const [researchObjective, setResearchObjective] = useState('')
  const [researchGeography, setResearchGeography] = useState('')
  const [previousResearchJobId, setPreviousResearchJobId] = useState<string | null>(null)
  const [researchType, setResearchType] = useState<'market_validation' | 'niche_discovery'>('market_validation')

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
      let data: any = {}
      try { data = await response.json() } catch { /* respuesta sin JSON */ }
      throw new Error(getErrorMessage(data, `Error en la solicitud (${response.status}).`))
    }
    return response
  }

  function logout() {
    localStorage.removeItem('officeflow_token')
    setToken(null); setMessages([]); setConversations([]); setConversationId(null); setPendingJob(null)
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
      localStorage.setItem('officeflow_token', data.access_token); setToken(data.access_token)
    } catch (err) { setError(err instanceof Error ? err.message : 'Error de autenticación.') }
    finally { setAuthLoading(false) }
  }

  async function loadConversations() {
    const response = await api('/conversations')
    setConversations(await response.json())
  }

  async function selectConversation(id: string) {
    if (loading || loadingHistory) return
    setConversationId(id); setMessages([]); setInput(''); setSelectedFiles([]); setPendingJob(null); setLatestJob(null); setError(''); setLoadingHistory(true)
    setActiveResearchJobId(null); setResearchJobStatus(null); setResearchPollError(null); setPreviousResearchJobId(null)
    try {
      const response = await api(`/conversations/${id}/messages`)
      const data: ConversationDetail = await response.json()
      setMessages(data.messages.map(message => ({ id: message.id, role: message.role === 'user' ? 'user' : 'assistant', content: message.content })))
      await restoreLatestResearch(id)
    } catch (err) { setError(err instanceof Error ? err.message : 'No se pudo recuperar el historial.') }
    finally { setLoadingHistory(false) }
  }

  async function restoreLatestResearch(conversationId: string) {
    try {
      const response = await api(`/research-jobs?conversation_id=${conversationId}`)
      const jobs = await response.json()
      if (Array.isArray(jobs) && jobs.length > 0) setActiveResearchJobId(jobs[0].job_id)
    } catch { /* Re-display is best-effort: the conversation stays usable without it. */ }
  }

  useEffect(() => { if (token) loadConversations().catch(err => setError(err.message)) }, [token])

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
    if (selectedFiles.length === 0) { setError('Adjuntá al menos un archivo para enviar una tarea. Para profundizar una investigación, usá el formulario de investigación.'); return }
    setLoading(true); setError(''); setInput('')
    setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'user', content: message }])
    try {
      const id = conversationId ?? crypto.randomUUID()
      setConversationId(id)
      const response = await api('/jobs', { method: 'POST', body: JSON.stringify({
        conversation_id: id, instructions: message, file_ids: selectedFiles.map(file => file.file_id),
      }) })
      const job: JobResult = await response.json()
      addJobMessage(job)
      await loadConversations()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo crear el Job.')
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
  }

  async function submitResearch(event?: FormEvent) {
    event?.preventDefault()
    const market = researchMarket.trim()
    const targetSegment = researchTargetSegment.trim()
    const objective = researchObjective.trim()
    if (!market || !targetSegment || !objective) { setError('Por favor completá los campos obligatorios.'); return }
    setLoading(true); setError('')
    try {
      let targetConversationId = conversationId
      if (!targetConversationId) {
        targetConversationId = await createConversation(`Investigación: ${market}`)
        setConversationId(targetConversationId)
      }
      const response = await api('/research-jobs', { method: 'POST', body: JSON.stringify({
        conversation_id: targetConversationId, market, target_segment: targetSegment, objective,
        geography: researchGeography.trim() || null, language: 'es', max_results_per_query: 5,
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
      await loadConversations().catch(() => {})
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo registrar la investigación.')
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
    setConversationId(null); setMessages([]); setInput(''); setSelectedFiles([]); setPendingJob(null); setLatestJob(null); setError('')
    // Clear research state too, mirroring selectConversation: an active job
    // would otherwise keep polling and leave its status panel on the fresh chat.
    setActiveResearchJobId(null); setResearchJobStatus(null); setResearchPollError(null); setPreviousResearchJobId(null)
  }

  if (!token) return (
    <main className="auth-screen"><form className="auth-card" onSubmit={authenticate}>
      <h1>OfficeFlow AI</h1><p>{authMode === 'login' ? 'Ingresá a tu cuenta' : 'Creá tu cuenta'}</p>
      <label>Email<input type="email" value={email} onChange={e => setEmail(e.target.value)} required /></label>
      <label>Contraseña<input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={8} required /></label>
      {error && <div className="error-message">{error}</div>}
      <button type="submit" disabled={authLoading}>{authLoading ? 'Procesando...' : authMode === 'login' ? 'Iniciar sesión' : 'Registrarme'}</button>
      <button type="button" className="text-button" onClick={() => { setAuthMode(authMode === 'login' ? 'register' : 'login'); setError('') }}>
        {authMode === 'login' ? '¿No tenés cuenta? Registrate' : 'Ya tengo cuenta. Iniciar sesión'}
      </button>
    </form></main>
  )

  return <div className="app">
    <aside className="sidebar">
      <div className="brand"><h2>OfficeFlow AI</h2><span>Asistente administrativo</span></div>
      <button className="new-chat-button" onClick={newConversation} disabled={loading || loadingHistory}>+ Nueva conversación</button>
      <div className="conversation-list"><h4>Conversaciones</h4>
        {conversations.length === 0 ? <p className="empty-conversations">Todavía no hay conversaciones.</p> : conversations.map(conversation =>
          <button key={conversation.id} className={`conversation-item ${conversationId === conversation.id ? 'active' : ''}`} onClick={() => selectConversation(conversation.id)} disabled={loading || loadingHistory} title={conversation.title}>{conversation.title}</button>
        )}
      </div>
      <div className="sidebar-footer">OfficeFlow AI<span>Versión inicial</span><button className="text-button" onClick={logout}>Cerrar sesión</button></div>
    </aside>
    <main className="chat-container">
      <header className="chat-header"><h3>Asistente</h3><span className="connection-status"><span className="status-dot" />Backend conectado</span></header>
      <section className="messages">
        {loadingHistory ? <div className="welcome"><h1>Recuperando conversación...</h1></div> : messages.length === 0 ? <div className="welcome"><h1>¿En qué puedo ayudarte?</h1><p>Adjuntá un CSV o XLSX y describí qué necesitás hacer.</p></div> : messages.map(message => <div key={message.id} className={`message ${message.role}`}>
          <div className="message-role">{message.role === 'user' ? 'Vos' : 'OfficeFlow AI'}</div><div className="message-content">{message.content}</div>
        </div>)}
        {messages.length > 0 && latestJob?.status === 'plan_ready' && <div className="job-panel"><h4>Plan generado</h4>{latestJob.plan.map((operation, index) => <div className="operation" key={`${operation.operation}-${index}`}><strong>{index + 1}. {operation.operation}</strong><p>{operation.description}</p><small>Archivo: {operation.target}</small><pre>{JSON.stringify(operation.parameters, null, 2)}</pre></div>)}{latestJob.expected_validations.length > 0 && <p>Validaciones: {latestJob.expected_validations.join(', ')}</p>}</div>}
        {researchPollError ? (
          <div className="message assistant">
            <div className="message-role">OfficeFlow AI</div>
            <div className="message-content">
              La investigación no pudo completarse.<br />
              <small className="error">{researchPollError}</small>
            </div>
          </div>
        ) : activeResearchJobId && researchJobStatus && isTerminalStatus(researchJobStatus.status) ? (
          researchJobStatus.status === 'approved' || researchJobStatus.status === 'review_required' ? (
            <div className="message assistant">
              <div className="message-role">OfficeFlow AI</div>
              <div className="message-content">
                {researchJobStatus.result ? (
                  <ResearchReportView result={researchJobStatus.result} />
                ) : (
                  <span>Investigación completada.</span>
                )}
                {researchJobStatus.result && (
                  <button type="button" className="deepen-button" onClick={() => deepenResearch(researchJobStatus)}>
                    Profundizar esta investigación
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div className="message assistant">
              <div className="message-role">OfficeFlow AI</div>
              <div className="message-content">La investigación no pudo completarse (estado: {researchJobStatus.status}).</div>
            </div>
          )
        ) : activeResearchJobId ? (
          <div className="message assistant">
            <div className="message-role">OfficeFlow AI</div>
            <div className="message-content loading-text">
              Investigación en curso…
              {researchJobStatus?.pollingEndedWhileRunning && (
                <><br /><small>El seguimiento automático alcanzó el límite de intentos; la investigación continúa en el servidor.</small></>
              )}
            </div>
          </div>
        ) : null}
        {loading && <div className="message assistant"><div className="message-role">OfficeFlow AI</div><div className="message-content loading-text">Procesando tu solicitud...</div></div>}
        {error && <div className="error-message">{error}</div>}
      </section>
      <footer className="input-area">
        {selectedFiles.length > 0 && <div className="selected-files">{selectedFiles.map(file => <span key={file.file_id}>{file.filename}<button onClick={() => setSelectedFiles(items => items.filter(item => item.file_id !== file.file_id))}>×</button></span>)}</div>}
        <form className="research-form" onSubmit={submitResearch}>
          <label>Tipo de investigación
            <select value={researchType} onChange={e => setResearchType(e.target.value as 'market_validation' | 'niche_discovery')} disabled={loading}>
              <option value="market_validation">Producto / mercado específico</option>
              <option value="niche_discovery">Descubrimiento de nichos</option>
            </select>
          </label>
          <label>{researchType === 'niche_discovery' ? 'Categoría base' : 'Mercado'}<input type="text" value={researchMarket} onChange={e => setResearchMarket(e.target.value)} placeholder={researchType === 'niche_discovery' ? 'p. ej., productos digitales, plantillas, educación' : 'p. ej., fintech en Argentina'} disabled={loading} /></label>
          <label>Segmento objetivo<input type="text" value={researchTargetSegment} onChange={e => setResearchTargetSegment(e.target.value)} placeholder={researchType === 'niche_discovery' ? 'p. ej., creadores de contenido, estudiantes' : 'p. ej., usuarios de billeteras digitales'} disabled={loading} /></label>
          <label>Objetivo<textarea value={researchObjective} onChange={e => setResearchObjective(e.target.value)} placeholder={researchType === 'niche_discovery' ? '¿Qué nichos rentables buscás y para qué tipo de producto digital?' : '¿Qué querés averiguar?'} rows={2} disabled={loading} /></label>
          <label>Geografía (opcional)<input type="text" value={researchGeography} onChange={e => setResearchGeography(e.target.value)} placeholder="p. ej., Argentina" disabled={loading} /></label>
          <button type="submit" disabled={loading}>{loading ? 'Registrando...' : previousResearchJobId ? 'Profundizar investigación' : 'Registrar investigación'}</button>
        </form>
        {researchType === 'niche_discovery' && (
          <p className="deepen-hint">El agente genera los nichos candidatos por vos, investiga cada uno y devuelve un ranking de los más rentables con un producto digital sugerido.</p>
        )}
        {previousResearchJobId && (
          <p className="deepen-hint">Profundizando la investigación anterior: se conservan los hallazgos previos y se diferencian los nuevos.</p>
        )}
        {!activeResearchJobId && selectedFiles.length === 0 && researchMarket === '' && (
          <button type="button" onClick={() => setError('Seleccioná una tarea con archivos para comenzar')} disabled={loading}>Comenzar tarea</button>
        )}
        <div className="input-wrapper">
          <input ref={fileInput} type="file" accept=".csv,.xlsx" multiple hidden onChange={uploadFiles} />
          <button type="button" className="attach-button" onClick={() => fileInput.current?.click()} disabled={loading || uploading || pendingJob !== null}>＋</button>
          <textarea value={input} onChange={event => setInput(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); pendingJob ? respondToClarification() : sendMessage() } }} placeholder={pendingJob ? 'Respondé la aclaración...' : 'Escribí tu instrucción...'} rows={1} disabled={loading || loadingHistory || uploading} />
          <button onClick={pendingJob ? respondToClarification : sendMessage} disabled={!input.trim() || loading || loadingHistory || uploading}>{loading ? '...' : pendingJob ? 'Responder' : 'Enviar'}</button>
        </div>
        {uploading && <p>Subiendo archivos...</p>}
        <p>{pendingJob ? 'Tu respuesta continuará el mismo trabajo.' : activeResearchJobId ? 'La investigación está en proceso.' : 'Formatos admitidos: CSV y XLSX. OfficeFlow AI puede cometer errores.'}</p>
      </footer>
    </main>
  </div>
}

export default App
