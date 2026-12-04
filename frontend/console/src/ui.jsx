import { createContext, useCallback, useContext, useState } from 'react'
import { Icon } from './icons.jsx'
import { num, STATUS } from './format.js'

export function Pr({ p, title }) {
  const level = p ? p[1] : '3'
  return (
    <span className={`pr pr${level}`} title={title}>
      {p || 'P3'}
    </span>
  )
}

export function Chip({ kind = 'gy', icon, children, title }) {
  return (
    <span className={`chip c-${kind}`} title={title}>
      {icon && <Icon name={icon} size={13} />}
      {children}
    </span>
  )
}

export function StatusChip({ s }) {
  const [label, kind] = STATUS[s] || [s, 'gy']
  return <Chip kind={kind}>{label}</Chip>
}

export function Conf({ v, threshold = 0.5 }) {
  if (v == null) return <span className="muted">–</span>
  const col = v >= threshold ? 'var(--current-d)' : 'var(--saffron-d)'
  return (
    <span className="conf">
      <span className="bar">
        <i style={{ width: `${Math.round(Math.min(1, v) * 100)}%`, background: col }} />
      </span>
      <span className="mono sm">{num(v)}</span>
    </span>
  )
}

// Shows masked text with identifier tokens such as [PHONE_1] set apart.
export function Masked({ text, className = 'said' }) {
  const parts = (text || '').split(/(\[[A-Z]+_\d+\])/g)
  return (
    <div className={className}>
      {parts.map((p, i) =>
        /^\[[A-Z]+_\d+\]$/.test(p) ? (
          <span key={i} className="tok" title="Masked before any model saw it">
            {p}
          </span>
        ) : (
          p
        ),
      )}
    </div>
  )
}

export function Empty({ icon = 'check', title, children }) {
  return (
    <div className="empty">
      <div className="ic">
        <Icon name={icon} size={26} color="#23A873" sw={2.2} />
      </div>
      <div className="t1">{title}</div>
      {children && <div className="sm slate" style={{ marginTop: 4 }}>{children}</div>}
    </div>
  )
}

export function ApiDown({ error }) {
  return (
    <div className="offline">
      <b>Cannot load data.</b>{' '}
      {error?.status === 0 ? (
        <>
          Start the backend in <code>backend/</code> with <code>uvicorn arzi.api:app --port 8000</code>, then this page
          refreshes by itself.
        </>
      ) : (
        error?.message
      )}
    </div>
  )
}

export function Loading({ error }) {
  if (error) return <ApiDown error={error} />
  return (
    <div className="card pad" aria-busy="true">
      <div className="skel" style={{ width: '38%' }} />
      <div className="skel" style={{ width: '72%', marginTop: 14 }} />
      <div className="skel" style={{ width: '64%', marginTop: 10 }} />
    </div>
  )
}

const ToastCtx = createContext(() => {})

export function ToastProvider({ children }) {
  const [list, setList] = useState([])
  const push = useCallback((text, kind = 'ok') => {
    const id = Math.random().toString(36).slice(2)
    setList((l) => [...l, { id, text, kind }])
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), kind === 'err' ? 7000 : 4500)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {list.map((t) => (
          <div key={t.id} className={`toast ${t.kind === 'err' ? 'err' : ''}`}>
            <Icon name={t.kind === 'err' ? 'alert' : 'check'} size={16} />
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export const useToast = () => useContext(ToastCtx)
