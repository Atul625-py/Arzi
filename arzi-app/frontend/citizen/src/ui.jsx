import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from './api.js'
import { useT } from './i18n.js'

// Line icons on a 24-point grid with round ends: the same family as the officer console.
const PATHS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3"/>',
  camera: '<path d="M4 8h3l1.6-2.4h6.8L17 8h3v11H4z"/><circle cx="12" cy="13.2" r="3.4"/>',
  type: '<path d="M4 6h16M4 11h16M4 16h10"/>',
  pin: '<path d="M12 21s-6.5-6.1-6.5-11a6.5 6.5 0 0 1 13 0c0 4.9-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  check: '<path d="M5 12.5l4.2 4.2L19 7"/>',
  alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.2" r=".6"/>',
  users: '<circle cx="9" cy="8.5" r="3.2"/><path d="M3 19.5c.6-3.3 3-5.2 6-5.2s5.4 1.9 6 5.2"/><circle cx="17" cy="9" r="2.5"/><path d="M16.5 14.4c2.4.3 4 1.9 4.5 4.6"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
  phone: '<path d="M6.6 3.5h2.6l1.4 4.1-2 1.6a12 12 0 0 0 6.2 6.2l1.6-2 4.1 1.4v2.6a2 2 0 0 1-2.1 2A16.5 16.5 0 0 1 4.6 5.6a2 2 0 0 1 2-2.1z"/>',
  speaker: '<path d="M4.5 9.5h3.5l4.5-4v13l-4.5-4H4.5z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11"/>',
  arrow_left: '<path d="M14.5 6l-6 6 6 6"/>',
  chevron: '<path d="M9.5 6l6 6-6 6"/>',
  search: '<circle cx="11" cy="11" r="6"/><path d="M15.5 15.5L20 20"/>',
  x: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  cluster: '<circle cx="8" cy="9" r="3"/><circle cx="16" cy="8" r="2.4"/><circle cx="13" cy="16" r="3.2"/>',
  spark: '<path d="M12 4v4M12 16v4M4 12h4M16 12h4"/><circle cx="12" cy="12" r="1.6"/>',
  locate: '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="7.5"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2"/>',
  drop: '<path d="M12 3.5s-6 6.6-6 10.6a6 6 0 0 0 12 0c0-4-6-10.6-6-10.6z"/>',
  bolt: '<path d="M13 3L5 13.5h6L10 21l8-10.5h-6z"/>',
  bulb: '<path d="M9 17.5h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.2v1.5h5V16c0-.8.4-1.6 1.1-2.2A6 6 0 0 0 12 3z"/>',
  trash: '<path d="M5 7h14M10 7V4.5h4V7M7 7l1 13h8l1-13"/>',
  waves: '<path d="M3 9c2-2 4-2 6 0s4 2 6 0 4-2 6 0M3 15c2-2 4-2 6 0s4 2 6 0 4-2 6 0"/>',
  road: '<path d="M8 3L4 21M16 3l4 18M12 4v3M12 10.5v3M12 17v3"/>',
  bag: '<path d="M5 8h14l-1 12H6z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>',
  doc: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
  plus: '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M12 8v8M8 12h8"/>',
}

export const CATEGORY_ICON = {
  water_supply: 'drop',
  electricity: 'bolt',
  street_lighting: 'bulb',
  sanitation: 'trash',
  drainage_sewer: 'waves',
  roads: 'road',
  ration_pds: 'bag',
  pensions_welfare: 'users',
  land_revenue: 'doc',
  public_health: 'plus',
}

export function Icon({ name, size = 20, color = 'currentColor', sw = 1.8, style }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke={color}
      strokeWidth={sw}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{ flex: 'none', ...style }}
      dangerouslySetInnerHTML={{ __html: PATHS[name] || '' }}
    />
  )
}

export function LogoMark({ size = 26 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label="Arzi" style={{ flex: 'none' }}>
      <path d="M15 44 C 25 44, 25 32, 34 32 C 42 32, 43 45, 51 45" fill="none" stroke="#C9D3E3" strokeWidth="5" strokeLinecap="round" />
      <path d="M15 44 C 25 44, 25 32, 34 32 C 42 32, 43 19, 51 19" fill="none" stroke="#0E9FB0" strokeWidth="5" strokeLinecap="round" />
      <circle cx="51" cy="19" r="6" fill="#0A1226" />
      <circle cx="15" cy="44" r="8" fill="#F59B2B" />
    </svg>
  )
}

export function Chip({ icon, tone = 'cy', children }) {
  return (
    <span className={`chip t-${tone}`}>
      {icon && <Icon name={icon} size={14} />}
      {children}
    </span>
  )
}

export function LangToggle() {
  const { lang, setLang } = useT()
  return (
    <div className="lang" role="group" aria-label="भाषा / Language">
      <button className={lang === 'hi' ? 'on' : ''} onClick={() => setLang('hi')} aria-pressed={lang === 'hi'}>
        हिंदी
      </button>
      <button className={lang === 'en' ? 'on' : ''} onClick={() => setLang('en')} aria-pressed={lang === 'en'}>
        English
      </button>
    </div>
  )
}

export function BackBar({ title, to, dark }) {
  const nav = useNavigate()
  const { t } = useT()
  return (
    <div className={`backbar ${dark ? 'dark' : ''}`}>
      <button className="iconbtn" onClick={() => (to ? nav(to) : nav(-1))} aria-label={t.back}>
        <Icon name="arrow_left" size={22} />
      </button>
      <h1>{title}</h1>
      <LangToggle />
    </div>
  )
}

export function Spinner({ label }) {
  return (
    <div className="spin" role="status" aria-live="polite">
      <span className="ring" />
      <span>{label}</span>
    </div>
  )
}

export function Alert({ children, tone = 'al' }) {
  return (
    <div className={`alert t-${tone}`} role="alert">
      <Icon name="alert" size={18} />
      <div>{children}</div>
    </div>
  )
}

// Helpline buttons: tapping one opens the phone's dialler.
export function CallButtons({ contacts }) {
  const { lang } = useT()
  return (
    <div className="calls">
      {contacts.map((c) => (
        <a key={c.number} className="call" href={`tel:${c.number}`}>
          <Icon name="phone" size={22} />
          <span className="num">{c.number}</span>
          <span className="lbl">{lang === 'hi' ? c.label_hi : c.label_en}</span>
        </a>
      ))}
    </div>
  )
}

// Text with identifiers such as [PHONE_1] shown as small grey labels.
export function Masked({ text }) {
  const parts = (text || '').split(/(\[[A-Z]+_\d+\])/g)
  return (
    <p className="masked">
      {parts.map((p, i) =>
        /^\[[A-Z]+_\d+\]$/.test(p) ? (
          <span key={i} className="tok">
            {p}
          </span>
        ) : (
          p
        ),
      )}
    </p>
  )
}

// A bottom sheet for choices (the place list, and the privacy notice from the read-back).
export function Sheet({ title, onClose, children }) {
  const { t } = useT()
  const box = useRef(null)
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    box.current?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="sheet-wrap" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={box} onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <h2>{title}</h2>
          <button className="iconbtn" onClick={onClose} aria-label={t.back}>
            <Icon name="x" size={22} />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

let placesCache = null

export function PlacePicker({ onPick, onClose }) {
  const { t, lang } = useT()
  const [all, setAll] = useState(placesCache)
  const [q, setQ] = useState('')
  const [err, setErr] = useState(false)
  useEffect(() => {
    if (placesCache) return
    api
      .places()
      .then((rows) => {
        placesCache = rows
        setAll(rows)
      })
      .catch(() => setErr(true))
  }, [])
  const SHOW = 80 // with LGD villages imported the list runs to hundreds; draw the first few and let search do the rest
  const matches = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return (all || []).filter((p) => !needle || p.name.toLowerCase().includes(needle) || p.name_hi.includes(q.trim()))
  }, [all, q])
  const rows = matches.slice(0, SHOW)
  return (
    <Sheet title={t.pickTitle} onClose={onClose}>
      <label className="search">
        <Icon name="search" size={18} />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t.searchPlace} aria-label={t.searchPlace} autoFocus />
      </label>
      {err && <Alert>{t.offline}</Alert>}
      {!all && !err && <Spinner label="" />}
      <ul className="plist">
        {rows.map((p) => (
          <li key={p.id}>
            <button onClick={() => onPick(p)}>
              <Icon name="pin" size={18} color="var(--current-d)" />
              <span className="pname">{lang === 'hi' ? p.name_hi : p.name}</span>
              <span className="pkind">
                {t[`kind_${p.kind}`] || p.kind}
                {p.demo ? ` · ${t.demoMark}` : ''}
              </span>
            </button>
          </li>
        ))}
        {all && rows.length === 0 && <li className="none">{t.noMatch}</li>}
        {matches.length > SHOW && <li className="none">{t.pickMore(matches.length - SHOW)}</li>}
      </ul>
    </Sheet>
  )
}

// Ask the phone for its position. Needs a secure page (https or localhost).
export function requestGps(t) {
  return new Promise((resolve, reject) => {
    if (!window.isSecureContext || !navigator.geolocation) {
      reject(new Error(t.gpsInsecure))
      return
    }
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lon: p.coords.longitude, acc: Math.round(p.coords.accuracy) }),
      () => reject(new Error(t.gpsDenied)),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 },
    )
  })
}
