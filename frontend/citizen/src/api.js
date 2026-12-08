// The citizen app talks to the Arzi API only through these calls.

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function req(path, { method = 'GET', json, form } = {}) {
  let res
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: json !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: json !== undefined ? JSON.stringify(json) : form,
    })
  } catch {
    throw new ApiError('offline', 0)
  }
  let data = null
  try {
    data = await res.json()
  } catch {
    /* empty body */
  }
  if (!res.ok) throw new ApiError(typeof data?.detail === 'string' ? data.detail : `${res.status}`, res.status)
  return data
}

const enc = encodeURIComponent
const where = (gps) => ({ lat: gps ? gps.lat : null, lon: gps ? gps.lon : null })

export const api = {
  preview: (text, gps) => req('/preview', { method: 'POST', json: { text, ...where(gps) } }),
  places: () => req('/places'),
  health: () => req('/health'),
  draftText: (text, gps) => req('/drafts/text', { method: 'POST', json: { text, ...where(gps) } }),
  draftMedia: (file, kind, gps) => {
    const f = new FormData()
    f.append(kind, file, file.name)
    if (gps) {
      f.append('lat', String(gps.lat))
      f.append('lon', String(gps.lon))
    }
    return req('/drafts', { method: 'POST', form: f })
  },
  answer: (draftId, field, answer) => req(`/drafts/${enc(draftId)}/answer`, { method: 'POST', json: { field, answer } }),
  question: (draftId, questionId, answer) =>
    req(`/drafts/${enc(draftId)}/question`, { method: 'POST', json: { question_id: questionId, answer } }),
  confirm: (draftId, body = {}) => req(`/drafts/${enc(draftId)}/confirm`, { method: 'POST', json: body }),
  track: (ticket, key) => req(`/track/${enc(ticket)}?k=${enc(key || '')}`),
  feedback: (ticket, key, resolved, comment) =>
    req(`/track/${enc(ticket)}/feedback`, { method: 'POST', json: { k: key, resolved, comment: comment || null } }),
}
