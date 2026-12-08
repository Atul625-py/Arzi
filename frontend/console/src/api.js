// Thin client for the Arzi API. Every officer request carries the officer's name (and token, if the API sets one).

const NAME_KEY = 'arzi.officer.name'
const TOKEN_KEY = 'arzi.officer.token'

export function getOfficer() {
  try {
    return { name: localStorage.getItem(NAME_KEY) || 'Nodal officer', token: localStorage.getItem(TOKEN_KEY) || '' }
  } catch {
    return { name: 'Nodal officer', token: '' }
  }
}

export function saveOfficer({ name, token }) {
  try {
    localStorage.setItem(NAME_KEY, name)
    localStorage.setItem(TOKEN_KEY, token || '')
  } catch {
    /* private window: keep it for this visit only */
  }
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function req(path, { method = 'GET', body } = {}) {
  const o = getOfficer()
  const name = encodeURIComponent(o.name) // allows names in Hindi
  const headers = { 'X-Arzi-Officer': o.token ? `${o.token}:${name}` : name }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res
  try {
    res = await fetch(`/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  } catch {
    throw new ApiError('Cannot reach the Arzi API', 0)
  }
  let data = null
  try {
    data = await res.json()
  } catch {
    /* empty body */
  }
  if (!res.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : `${res.status} ${res.statusText}`
    throw new ApiError(detail, res.status)
  }
  return data
}

const enc = encodeURIComponent

export const api = {
  queue: () => req('/queue'),
  issue: (id) => req(`/issues/${enc(id)}`),
  postUpdate: (id, text, status) => req(`/issues/${enc(id)}/update`, { method: 'POST', body: { text, status } }),
  clearEmergency: (id, reason) => req(`/issues/${enc(id)}/clear-emergency`, { method: 'POST', body: { reason } }),
  review: () => req('/review'),
  incidents: (status = 'open') => req(`/incidents?status=${enc(status)}`),
  decideIncident: (id, action, reason) => req(`/incidents/${enc(id)}/decision`, { method: 'POST', body: { action, reason } }),
  decide: (itemId, body) => req(`/review/${itemId}/decision`, { method: 'POST', body }),
  contact: (itemId, reason) => req(`/items/${itemId}/contact`, { method: 'POST', body: { reason } }),
  map: (days) => req(`/map?days=${days}`),
  audit: (n) => req(`/audit?n=${n}`),
  offices: () => req('/offices'),
  categories: () => req('/categories'),
  health: () => req('/health'),
  reset: () => req('/admin/reset', { method: 'POST' }),
  seed: () => req('/admin/seed-demo', { method: 'POST' }),
  draftText: (text) => req('/drafts/text', { method: 'POST', body: { text } }),
  answer: (draftId, field, answer) => req(`/drafts/${draftId}/answer`, { method: 'POST', body: { field, answer } }),
  confirm: (draftId, insist = false) => req(`/drafts/${draftId}/confirm`, { method: 'POST', body: { insist } }),
}
