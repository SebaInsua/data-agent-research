import { useMemo, useRef } from 'react'
import type { ChangeEvent } from 'react'
import type { JobResult, Message, UploadedFile } from '../types'
import type { ResearchJobPollResult, ResearchJobStatusResponse } from '../research-job'
import { TERMINAL_STATUSES } from '../research-job'
import type { ExecutorJobPollResult } from '../executor-job'
import { isExecutorLiveStatus } from '../executor-job'
import { listResearchNiches } from '../executor-brief-from-research'
import { renderMarkdown } from '../markdown'
import { ResearchReportView } from '../research-report'
import { ResearchProgress } from './ResearchProgress'

const ASSISTANT_LABEL = 'ResearchFlow AI'

function MarkdownBody({ content }: { content: string }) {
  const html = useMemo(() => renderMarkdown(content), [content])
  return <div className="markdown-body" dangerouslySetInnerHTML={{ __html: html }} />
}

export interface ChatViewProps {
  conversationTitle: string
  messages: Message[]
  loadingHistory: boolean
  loading: boolean
  uploading: boolean
  pendingJob: JobResult | null
  latestJob: JobResult | null
  error: string
  activeResearchJobId: string | null
  researchJobStatus: ResearchJobPollResult | null
  researchPollError: string | null
  onCancelResearch(): void
  researchCancelling: boolean
  activeExecutorJobId: string | null
  executorJobStatus: ExecutorJobPollResult | null
  executorPollError: string | null
  backendOnline: boolean
  input: string
  selectedFiles: UploadedFile[]
  onInputChange(value: string): void
  onSend(): void
  onRespondClarification(): void
  onUploadFiles(event: ChangeEvent<HTMLInputElement>): void
  onRemoveFile(fileId: string): void
  onDeepen(job: ResearchJobStatusResponse): void
  onOpenResearch(): void
  onOpenExecutor(): void
  /** null = whole investigation; otherwise the niche_ranking index chosen by the user. */
  onRunExecutorFromResearch(nicheIndex: number | null): void
  onExport(): void
  onToggleSidebar(): void
}

/** Chat column: header, message list (markdown for assistant messages), job/research panels, input area. */
export function ChatView(props: ChatViewProps) {
  const fileInput = useRef<HTMLInputElement>(null)
  const isTerminal = (status: string): boolean => (TERMINAL_STATUSES as readonly string[]).includes(status)
  const researchReport = props.researchJobStatus?.result ?? null
  const nicheOptions = researchReport ? listResearchNiches(researchReport.report_jsonb) : []
  const executorBusy =
    props.activeExecutorJobId !== null &&
    props.executorJobStatus !== null &&
    isExecutorLiveStatus(props.executorJobStatus.status)

  return (
    <main className="chat-container">
      <header className="chat-header">
        <div className="chat-header-left">
          <button type="button" className="icon-button" aria-label="Mostrar u ocultar la barra lateral" onClick={props.onToggleSidebar}>
            ☰
          </button>
          <h3 className="chat-title" title={props.conversationTitle}>{props.conversationTitle}</h3>
        </div>
        <div className="chat-header-right">
          <span className="connection-status">
            <span className={`status-dot ${props.backendOnline ? '' : 'offline'}`} />
            {props.backendOnline ? 'Conectado' : 'Sin conexión'}
          </span>
          <button
            type="button"
            className="header-button"
            onClick={props.onExport}
            disabled={props.messages.length === 0}
            title={props.messages.length === 0 ? 'No hay mensajes para exportar todavía' : 'Exportar la conversación a .md'}
          >
            Exportar .md
          </button>
          <button type="button" className="header-button accent" onClick={props.onOpenResearch}>
            Investigación
          </button>
          <button type="button" className="header-button" onClick={props.onOpenExecutor}>
            Ejecutor
          </button>
        </div>
      </header>

      <section className="messages">
        {props.loadingHistory ? (
          <div className="welcome"><h1>Recuperando conversación...</h1></div>
        ) : props.messages.length === 0 ? (
          <div className="welcome">
            <h1>¿En qué puedo ayudarte?</h1>
            <p>Haceme preguntas puntuales sobre tu investigación y te respondo. Si querés trabajar con un CSV o XLSX, adjuntalo y describí la tarea.</p>
            <button type="button" className="header-button accent" onClick={props.onOpenResearch}>
              Iniciar una investigación
            </button>
          </div>
        ) : (
          props.messages.map(message => (
            <div key={message.id} className={`message ${message.role}`}>
              <div className="message-role">{message.role === 'user' ? 'Vos' : ASSISTANT_LABEL}</div>
              <div className="message-content">
                {message.role === 'assistant' ? <MarkdownBody content={message.content} /> : message.content}
              </div>
            </div>
          ))
        )}

        {props.messages.length > 0 && props.latestJob?.status === 'plan_ready' && (
          <div className="job-panel">
            <h4>Plan generado</h4>
            {props.latestJob.plan.map((operation, index) => (
              <div className="operation" key={`${operation.operation}-${index}`}>
                <strong>{index + 1}. {operation.operation}</strong>
                <p>{operation.description}</p>
                <small>Archivo: {operation.target}</small>
                <pre>{JSON.stringify(operation.parameters, null, 2)}</pre>
              </div>
            ))}
            {props.latestJob.expected_validations.length > 0 && <p>Validaciones: {props.latestJob.expected_validations.join(', ')}</p>}
          </div>
        )}

        {props.researchPollError ? (
          <div className="message assistant">
            <div className="message-role">{ASSISTANT_LABEL}</div>
            <div className="message-content">
              La investigación no pudo completarse.<br />
              <small className="error">{props.researchPollError}</small>
            </div>
          </div>
        ) : props.activeResearchJobId && props.researchJobStatus && isTerminal(props.researchJobStatus.status) ? (
          props.researchJobStatus.status === 'approved' || props.researchJobStatus.status === 'review_required' ? (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content">
                {props.researchJobStatus.result ? (
                  <ResearchReportView result={props.researchJobStatus.result} />
                ) : (
                  <span>Investigación completada.</span>
                )}
                {props.researchJobStatus.result && (
                  <button type="button" className="deepen-button" onClick={() => props.onDeepen(props.researchJobStatus as ResearchJobStatusResponse)}>
                    Profundizar esta investigación
                  </button>
                )}
                {researchReport && (
                  <div className="executor-launch-row" role="group" aria-label="Lanzar el ejecutor desde esta investigación">
                    {nicheOptions.length > 0 ? (
                      nicheOptions.map(option => (
                        <button
                          key={option.index}
                          type="button"
                          className="header-button"
                          disabled={executorBusy}
                          title={executorBusy ? 'El ejecutor ya está generando el artefacto de esta conversación' : `Completar el brief desde el nicho «${option.label}»`}
                          onClick={() => props.onRunExecutorFromResearch(option.index)}
                        >
                          Ejecutar «{option.label}»
                        </button>
                      ))
                    ) : (
                      <button
                        type="button"
                        className="header-button"
                        disabled={executorBusy}
                        title={executorBusy ? 'El ejecutor ya está generando el artefacto de esta conversación' : 'Completar el brief desde toda la investigación'}
                        onClick={() => props.onRunExecutorFromResearch(null)}
                      >
                        Ejecutar con esta investigación
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          ) : props.researchJobStatus.status === 'cancelled' ? (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content">Investigación cancelada.</div>
            </div>
          ) : (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content">La investigación no pudo completarse (estado: {props.researchJobStatus.status}).</div>
            </div>
          )
        ) : props.activeResearchJobId ? (
          props.researchJobStatus ? (
            <ResearchProgress status={props.researchJobStatus} onCancel={props.onCancelResearch} cancelling={props.researchCancelling} />
          ) : (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content loading-text">Investigación en curso…</div>
            </div>
          )
        ) : null}

        {props.executorPollError ? (
          <div className="message assistant">
            <div className="message-role">{ASSISTANT_LABEL}</div>
            <div className="message-content">
              El ejecutor no pudo completarse.<br />
              <small className="error">{props.executorPollError}</small>
            </div>
          </div>
        ) : props.activeExecutorJobId && props.executorJobStatus ? (
          props.executorJobStatus.status === 'review_required' ? (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content">
                El artefacto está listo para tu revisión.
                <button type="button" className="deepen-button" onClick={props.onOpenExecutor}>
                  Revisar artefacto
                </button>
              </div>
            </div>
          ) : props.executorJobStatus.status === 'approved' ? (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content">Artefacto aprobado.</div>
            </div>
          ) : props.executorJobStatus.status === 'rejected' ? (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content">Artefacto rechazado.</div>
            </div>
          ) : isExecutorLiveStatus(props.executorJobStatus.status) ? (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content loading-text">El ejecutor está generando el artefacto…</div>
            </div>
          ) : (
            <div className="message assistant">
              <div className="message-role">{ASSISTANT_LABEL}</div>
              <div className="message-content">El ejecutor no pudo completar el trabajo (estado: {props.executorJobStatus.status}).</div>
            </div>
          )
        ) : null}

        {props.loading && (
          <div className="message assistant">
            <div className="message-role">{ASSISTANT_LABEL}</div>
            <div className="message-content loading-text">Procesando tu solicitud...</div>
          </div>
        )}
        {props.error && <div className="error-message">{props.error}</div>}
      </section>

      <footer className="input-area">
        {props.selectedFiles.length > 0 && (
          <div className="selected-files">
            {props.selectedFiles.map(file => (
              <span key={file.file_id}>
                {file.filename}
                <button type="button" aria-label={`Quitar ${file.filename}`} onClick={() => props.onRemoveFile(file.file_id)}>×</button>
              </span>
            ))}
          </div>
        )}
        <div className="input-wrapper">
          <input ref={fileInput} type="file" accept=".csv,.xlsx" multiple hidden onChange={props.onUploadFiles} />
          <button
            type="button"
            className="attach-button"
            aria-label="Adjuntar archivos"
            onClick={() => fileInput.current?.click()}
            disabled={props.loading || props.uploading || props.pendingJob !== null}
          >
            ＋
          </button>
          <textarea
            value={props.input}
            onChange={event => props.onInputChange(event.target.value)}
            onKeyDown={event => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                if (props.pendingJob) props.onRespondClarification()
                else props.onSend()
              }
            }}
            placeholder={props.pendingJob ? 'Respondé la aclaración...' : 'Escribí tu instrucción...'}
            rows={1}
            disabled={props.loading || props.loadingHistory || props.uploading}
          />
          <button
            type="button"
            onClick={props.pendingJob ? props.onRespondClarification : props.onSend}
            disabled={!props.input.trim() || props.loading || props.loadingHistory || props.uploading}
          >
            {props.loading ? '...' : props.pendingJob ? 'Responder' : 'Enviar'}
          </button>
        </div>
        {props.uploading && <p className="input-hint">Subiendo archivos...</p>}
        <p className="input-hint">
          {props.pendingJob
            ? 'Tu respuesta continuará el mismo trabajo.'
            : props.selectedFiles.length > 0
              ? 'Con archivos adjuntos, el mensaje se envía como tarea (CSV o XLSX).'
              : props.activeResearchJobId
                ? 'La investigación está en proceso; podés seguir preguntando en el chat.'
                : 'Preguntame lo que necesites. Adjuntá un CSV o XLSX para enviar una tarea. ResearchFlow AI puede cometer errores.'}
        </p>
      </footer>
    </main>
  )
}
