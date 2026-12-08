import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useData } from '../data.js'
import { usePoll } from '../hooks.js'
import { Icon } from '../icons.jsx'
import { Chip, Loading, Pr, StatusChip, useToast } from '../ui.jsx'
import { ago } from '../format.js'

// Suggested incidents (v0.5): different problems, often in different departments, open in the same area in the same
// days, that are commonly connected. An officer confirms or rejects; issues are never merged and no cause is claimed.
const TABS = [
  ['suggested', 'Waiting for a decision'],
  ['confirmed', 'Confirmed'],
  ['rejected', 'Not related'],
]

export default function Incidents() {
  const [tab, setTab] = useState('suggested')
  const { officer, deskOffice } = useData()
  const { data, error, reload } = usePoll(() => api.incidents(tab), [tab, officer.desk], 5000)
  if (!data) return <Loading error={error} />
  const counts = data.counts || {}
  return (
    <div>
      <h1 className="h1">
        Possibly connected problems
        <span className="hi" lang="hi">जुड़ी हुई समस्याएँ</span>
      </h1>
      <p className="sub" style={{ margin: '10px 0 18px' }}>
        Arzi suggests when open problems in the same area and the same days are commonly connected, such as a power cut and
        no water. These are suggestions from links the team wrote down, not findings: you confirm or reject each one, issues
        are never merged, and no office changes.
        {deskOffice && <> At the {deskOffice.short_en} desk you see the ones that involve it; the other office sees the same suggestion and its decision.</>}
      </p>
      <div className="row wrap gap6" style={{ marginBottom: 14 }}>
        {TABS.map(([id, label]) => (
          <button key={id} className={`chip c-gy ${tab === id ? 'on' : ''}`} onClick={() => setTab(id)}>
            {label} {counts[id] ? `(${counts[id]})` : ''}
          </button>
        ))}
      </div>
      {data.incidents.length === 0 && <div className="card pad slate">Nothing here.</div>}
      <div className="stack">
        {data.incidents.map((inc) => (
          <IncidentCard key={inc.id} inc={inc} onDone={reload} />
        ))}
      </div>
    </div>
  )
}

export function IncidentCard({ inc, onDone, compact = false }) {
  const toast = useToast()
  const { refreshAll, officer } = useData()
  const desk = officer?.desk
  const involved = !desk || inc.issues.some((i) => i.office_id === desk)
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const offices = [...new Set(inc.issues.map((i) => i.office).filter(Boolean))]

  async function decide(action) {
    setBusy(true)
    try {
      await api.decideIncident(inc.id, action, reason.trim())
      toast(action === 'confirm' ? 'Confirmed as one incident. Logged.' : 'Marked not related. It will not be suggested again. Logged.')
      setRejecting(false)
      refreshAll()
      onDone && onDone()
    } catch (e) {
      toast(e.message, 'err')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={`card pad incident ${inc.status}`}>
      <div className="row between wrap">
        <div className="row gap6 wrap">
          <b className="inc-title">{inc.label_en}</b>
          {inc.place_name && <span className="slate">in {inc.place_name}</span>}
          <Chip kind={inc.status === 'confirmed' ? 'cy' : inc.status === 'rejected' ? 'gy' : 'sa'}>
            {inc.status === 'suggested' ? 'Suggestion' : inc.status === 'confirmed' ? 'Confirmed' : 'Not related'}
          </Chip>
          {offices.length > 1 && <span className="slate">{offices.length} offices</span>}
        </div>
        <span className="mono sm muted">{inc.id}</span>
      </div>
      <div className="sm" style={{ margin: '8px 0' }}>
        <b>{inc.kind === 'backlog' ? 'Why it may matter:' : 'How they can be connected:'}</b> {inc.why_en}
      </div>
      <table className="tb">
        <thead>
          <tr><th>Issue</th><th>Place</th><th>Office</th><th>Priority</th><th>Complaints</th><th>First report</th></tr>
        </thead>
        <tbody>
          {inc.issues.map((i) => (
            <tr key={i.id}>
              <td>
                <Link to={`/issues/${i.id}`} style={{ textDecoration: 'underline' }}>{i.label}</Link>
                <div className="id">{i.id}</div>
              </td>
              <td className="sm">{i.place_name || '–'}</td>
              <td className="sm">
                {i.office || 'Not assigned'}
                {desk && (i.office_id === desk ? <span className="tag-mine">your desk</span> : <span className="tag-other">other department</span>)}
              </td>
              <td><Pr p={i.priority} /> <StatusChip s={i.status} /></td>
              <td className="mono sm">{i.member_count}</td>
              <td className="sm muted nw">{ago(i.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!compact && (
        <ul className="why" style={{ marginTop: 8 }}>
          {inc.evidence.map((e) => <li key={e}>{e}</li>)}
        </ul>
      )}
      {inc.status !== 'suggested' && (
        <div className="sm slate" style={{ marginTop: 8 }}>
          {inc.status === 'confirmed' ? 'Confirmed' : 'Marked not related'} by {inc.decided_by}
          {inc.reason ? `: ${inc.reason}` : ''}
        </div>
      )}
      {inc.status === 'suggested' && !involved && (
        <div className="sm slate" style={{ marginTop: 10 }}>
          This does not involve your desk; one of its offices or the district grievance cell decides it.
        </div>
      )}
      {inc.status === 'suggested' && involved && !rejecting && (
        <div className="row wrap gap6" style={{ marginTop: 10 }}>
          <button className="btn b-pri" disabled={busy} onClick={() => decide('confirm')}>
            <Icon name="check" size={15} />
            {inc.kind === 'backlog' ? 'Confirm: worth checking' : 'Confirm: one incident'}
          </button>
          <button className="btn b-out" disabled={busy} onClick={() => setRejecting(true)}>Not related…</button>
          <span className="sm slate">Confirming links the issues for coordination; each stays with its own office.</span>
        </div>
      )}
      {inc.status === 'suggested' && involved && rejecting && (
        <div className="row wrap gap6" style={{ marginTop: 10 }}>
          <input className="inp" style={{ flex: '1 1 320px' }} value={reason} onChange={(e) => setReason(e.target.value)}
                 placeholder="Why are they not related? For example: the pump was repaired, the power cut is elsewhere"
                 aria-label="Reason they are not related" />
          <button className="btn b-out" onClick={() => setRejecting(false)}>Cancel</button>
          <button className="btn b-pri" disabled={busy} onClick={() => decide('reject')}>Not related</button>
        </div>
      )}
    </div>
  )
}
