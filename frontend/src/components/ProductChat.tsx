import { useEffect, useMemo, useRef, useState } from 'react'
import type { ApiFn, ProductChatResponse } from '../product'
import { renderMarkdown } from '../markdown'

interface ProductChatMessage {
  id: string
  role: 'user' | 'agent' | 'event' | 'error'
  content: string
  /** Version recorded on `event` messages (the PDF version after an applied change). */
  version?: number
}

function MarkdownBody({ content }: { content: string }) {
  const html = useMemo(() => renderMarkdown(content), [content])
  return <div className="markdown-body" dangerouslySetInnerHTML={{ __html: html }} />
}

export interface ProductChatProps {
  jobId: string
  api: ApiFn
  /** Called when the agent applied a change: the viewer re-fetches the new PDF version. */
  onChanged(version: number): void
}

/**
 * Product chat pane (T7/S3-S4). Messages are client-side state per product
 * (D3 revised: no server persistence in v1). Replies come from
 * POST /executor-jobs/{job_id}/product-chat; on `changed=true` the parent
 * re-fetches the PDF blob. Errors are shown honestly — a reply is never
 * fabricated when the endpoint fails or is unavailable.
 */
export function ProductChat(props: ProductChatProps) {
  const [messages, setMessages] = useState<ProductChatMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const streamRef = useRef<HTMLDivElement>(null)

  // Reset the conversation when switching products (client-side per product, D3).
  useEffect(() => {
    setMessages([])
    setInput('')
  }, [props.jobId])

  useEffect(() => {
    const stream = streamRef.current
    if (stream) stream.scrollTop = stream.scrollHeight
  }, [messages, sending])

  async function send() {
    const message = input.trim()
    if (!message || sending) return
    setInput('')
    setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'user', content: message }])
    setSending(true)
    try {
      const response = await props.api(`/executor-jobs/${props.jobId}/product-chat`, {
        method: 'POST',
        body: JSON.stringify({ message }),
      })
      const data = (await response.json()) as ProductChatResponse
      setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'agent', content: data.reply }])
      if (data.changed) {
        setMessages(previous => [
          ...previous,
          { id: crypto.randomUUID(), role: 'event', content: 'del PDF actualizada', version: data.version },
        ])
        props.onChanged(data.version)
      }
    } catch (err) {
      setMessages(previous => [
        ...previous,
        {
          id: crypto.randomUUID(),
          role: 'error',
          content: `No pude conectar con el agente del producto: ${
            err instanceof Error ? err.message : 'error desconocido'
          }. No inventé una respuesta; reintentá en unos segundos.`,
        },
      ])
    } finally {
      setSending(false)
    }
  }

  return (
    <>
      <div className="pane-head">
        <strong>Agente del producto</strong>
        <span>puede cambiar el contenido</span>
      </div>
      <div className="product-chat-stream" ref={streamRef} aria-live="polite">
        {messages.length === 0 && (
          <p className="product-chat-empty">
            Preguntale por el contenido del producto o pedile un cambio: el agente lo aplica y el visor se actualiza.
          </p>
        )}
        {messages.map(message => {
          if (message.role === 'user') {
            return (
              <p className="product-msg product-msg-user" key={message.id}>{message.content}</p>
            )
          }
          if (message.role === 'event') {
            return (
              <p className="product-event" key={message.id}>
                Cambio aplicado — <b>versión {message.version ?? 'nueva'}</b> {message.content}
              </p>
            )
          }
          if (message.role === 'error') {
            return (
              <p className="product-msg product-msg-error" role="alert" key={message.id}>{message.content}</p>
            )
          }
          return (
            <div className="product-msg product-msg-agent" key={message.id}>
              <span className="product-msg-who">Agente</span>
              <MarkdownBody content={message.content} />
            </div>
          )
        })}
        {sending && <p className="product-msg product-msg-agent loading-text">El agente está respondiendo…</p>}
      </div>
      <form
        className="product-composer"
        onSubmit={event => {
          event.preventDefault()
          void send()
        }}
      >
        <input
          type="text"
          value={input}
          onChange={event => setInput(event.target.value)}
          placeholder="Preguntale o pedile un cambio al producto…"
          aria-label="Mensaje para el agente del producto"
          disabled={sending}
        />
        <button type="submit" className="btn btn-primary" disabled={!input.trim() || sending}>
          {sending ? '...' : 'Enviar'}
        </button>
      </form>
    </>
  )
}