import type { Message } from './types'

const ASSISTANT_LABEL = 'ResearchFlow AI'

function slugify(title: string): string {
  const slug = title
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60)
  return slug || 'conversacion'
}

/** Builds the conversation as Markdown and triggers a .md file download. */
export function exportConversationAsMarkdown(title: string, messages: Message[]): void {
  const lines: string[] = [
    `# ${title.trim() || 'Conversación'}`,
    '',
    `*Exportado el ${new Date().toLocaleString('es-AR')} · ResearchFlow AI*`,
    '',
  ]
  for (const message of messages) {
    lines.push(`## ${message.role === 'user' ? 'Vos' : ASSISTANT_LABEL}`, '', message.content, '')
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${slugify(title)}.md`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}
