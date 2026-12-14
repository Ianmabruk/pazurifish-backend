const SESSION_STORAGE_KEY = 'pazuri-legal-session-v1'

export function getLegalSessionId(): string {
  const existing = window.sessionStorage.getItem(SESSION_STORAGE_KEY)
  if (existing) return existing

  const sessionId = window.crypto?.randomUUID?.()
    || `session-${Date.now()}-${Math.random().toString(36).slice(2)}`
  window.sessionStorage.setItem(SESSION_STORAGE_KEY, sessionId)
  return sessionId
}
