import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useT } from '../i18n.js'
import { BackBar } from '../ui.jsx'

export default function Lookup() {
  const { t } = useT()
  const nav = useNavigate()
  const [ticket, setTicket] = useState('')
  const [code, setCode] = useState('')
  const ok = /^ARZ-[A-Z]{3}-\d{2}-\d{4,}$/.test(ticket.trim()) && code.trim().length === 6
  return (
    <div className="screen">
      <BackBar title={t.trackTitle} to="/" />
      <label className="field">
        {t.ticketLabel}
        <input value={ticket} onChange={(e) => setTicket(e.target.value.toUpperCase())} placeholder="ARZ-LKO-26-0028" autoCapitalize="characters" />
      </label>
      <label className="field">
        {t.codeLabel}
        <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} maxLength={6} autoCapitalize="characters" />
      </label>
      <button className="btn primary" disabled={!ok} onClick={() => nav(`/t/${ticket.trim()}?k=${code.trim()}`)}>
        {t.show}
      </button>
    </div>
  )
}
