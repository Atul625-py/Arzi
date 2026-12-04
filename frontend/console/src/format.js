// The API sends UTC timestamps without a zone suffix.
export function parseTs(iso) {
  if (!iso) return null
  return new Date(/Z$|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
}

export function ago(iso) {
  const d = parseTs(iso)
  if (!d) return ''
  const s = (Date.now() - d.getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} d ago`
}

export function hoursLabel(h) {
  if (h == null) return ''
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`
  if (h < 48) return `${Math.round(h)} h`
  return `${Math.round(h / 24)} d`
}

export function clock(iso) {
  const d = parseTs(iso)
  return d ? d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''
}

export function pct(x) {
  return x == null ? '–' : `${Math.round(x * 100)}%`
}

export function num(x, digits = 2) {
  return x == null ? '–' : Number(x).toFixed(digits)
}

export function shortOffice(o) {
  if (!o) return 'Not assigned'
  return o.short_en || o.office_short || (o.name_en || o.office_name || '').split(',')[0]
}

export const LANG = { hi: 'Hindi', 'hi-Latn': 'Hinglish', en: 'English', mixed: 'Mixed' }
export const CHANNEL_ICON = { voice: 'mic', photo: 'camera', web: 'type', telegram: 'type' }
export const AREA = { urban: 'Urban', rural: 'Rural', unknown: 'Unknown' }
export const STATUS = {
  open: ['Open', 'gy'],
  assigned: ['Assigned', 'bl'],
  in_progress: ['In progress', 'bl'],
  resolved: ['Resolved', 'ok'],
  merged: ['Merged', 'gy'],
}
export const LANE = {
  route: ['Routed automatically', 'cy'],
  review: ['Sent to a person', 'sa'],
  clarify: ['One question to the citizen', 'sa'],
  emergency: ['Emergency', 'al'],
  redirect: ['Belongs to another channel', 'gy'],
  split: ['Several problems', 'bl'],
  join_issue: ['Joined an issue', 'cy'],
}
