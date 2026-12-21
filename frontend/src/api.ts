// API base URL and error-message helpers shared across the app.

export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

export function friendlyValidationMessage(detail: unknown[]): string {
  const messages: string[] = []
  for (const item of detail) {
    const record = (item ?? {}) as { msg?: unknown }
    const msg = typeof record.msg === 'string' ? record.msg : ''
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

export function getErrorMessage(data: unknown, fallback: string): string {
  const record = (data ?? {}) as { detail?: unknown; message?: unknown }
  if (typeof record.detail === 'string') return record.detail
  if (Array.isArray(record.detail)) return friendlyValidationMessage(record.detail)
  if (typeof record.message === 'string') return record.message
  return fallback
}
