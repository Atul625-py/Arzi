import { createContext, useContext } from 'react'

// What the phone remembers between visits (this browser only), and what one complaint carries between screens.

const KEYS = { lang: 'arzi.lang', consent: 'arzi.consent', mine: 'arzi.mine' }

function get(key, fallback) {
  try {
    const v = localStorage.getItem(key)
    return v === null ? fallback : JSON.parse(v)
  } catch {
    return fallback
  }
}

function put(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* private window: remembered for this visit only */
  }
}

export const store = {
  lang: () => get(KEYS.lang, 'hi'),
  setLang: (v) => put(KEYS.lang, v),
  consent: () => get(KEYS.consent, false),
  setConsent: () => put(KEYS.consent, true),
  mine: () => get(KEYS.mine, []),
  addMine: (c) => put(KEYS.mine, [c, ...get(KEYS.mine, []).filter((x) => x.ticket !== c.ticket)].slice(0, 20)),
  keyFor: (ticket) => get(KEYS.mine, []).find((x) => x.ticket === ticket)?.key || null,
}

// One complaint in progress: the draft from the server, the acknowledgement, location and place choices.
export const AppCtx = createContext(null)
export const useApp = () => useContext(AppCtx)

// Status shown on "your complaints" and at the top of the tracking page.
export function statusOf(d) {
  if (!d) return null
  if (d.feedback && !d.feedback.resolved && !d.resolved) return 'reopened'
  if (d.resolved) return 'resolved'
  if (d.status === 'emergency') return 'emergency'
  const kinds = new Set((d.events || []).map((e) => e.kind))
  if (kinds.has('in_progress') || kinds.has('assigned')) return 'working'
  if ((d.items || []).length && d.items.every((i) => i.status === 'needs_review')) return 'review'
  return 'filed'
}

export const STATUS_TONE = { filed: 'gy', working: 'bl', resolved: 'ok', reopened: 'sa', review: 'sa', emergency: 'al' }

// The API sends UTC timestamps without a zone suffix.
export function when(iso, t, lang) {
  if (!iso) return ''
  const d = new Date(/Z$|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
  const loc = lang === 'hi' ? 'hi-IN' : 'en-IN'
  const time = d.toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' })
  const day = new Date()
  const same = (a, b) => a.toDateString() === b.toDateString()
  if (same(d, day)) return `${t.today}, ${time}`
  const y = new Date(day)
  y.setDate(day.getDate() - 1)
  if (same(d, y)) return `${t.yesterday}, ${time}`
  return `${d.toLocaleDateString(loc, { day: 'numeric', month: 'short' })}, ${time}`
}

export const MOBILE = /^(?:\+?91|0)?[6-9]\d{9}$/
export const cleanPhone = (s) => (s || '').replace(/[\s\-()]/g, '')
