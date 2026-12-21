import { marked } from 'marked'

// Single-user local app: safety strategy is (1) escape every raw HTML tag in
// the source before parsing, so no injected markup can survive, (2) neutralize
// dangerous link protocols (javascript:/vbscript:/data:) that markdown link
// syntax can still produce, and (3) cap the rendered length.

const MAX_RENDER_LENGTH = 50_000

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/**
 * Renders assistant message content to HTML. Input is escaped before parsing,
 * so the result only contains tags produced by the markdown grammar.
 */
export function renderMarkdown(content: string): string {
  const source = content.length > MAX_RENDER_LENGTH ? `${content.slice(0, MAX_RENDER_LENGTH)}\n\n… (contenido truncado)` : content
  const escaped = escapeHtml(source)
  const html = marked.parse(escaped, { breaks: true }) as string
  return html.replace(/href\s*=\s*"(?:javascript|vbscript|data)\s*:[^"]*"/gi, 'href="#"')
}
