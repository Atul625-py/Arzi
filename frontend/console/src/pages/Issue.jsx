import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api.js'
import { useData } from '../data.js'
import { usePoll } from '../hooks.js'
import { Icon } from '../icons.jsx'
import { Checks, Asked, EvidenceText, Facts, RuleCard } from '../evidence.jsx'
import { IncidentCard } from './Incidents.jsx'
import { Chip, Loading, Masked, Pr, StatusChip, useToast } from '../ui.jsx'
import { ago, AREA, CHANNEL_ICON, clock, hoursLabel, LANG, num, shortOffice, STATUS } from '../format.js'

export default function Issue() {
  const { id } = useParams()
  const { data: d, error, reload } = usePoll(() => api.issue(id), [id], 5000)
  const { refreshAll, officer, offices } = useData()
  const [moving, setMoving] = useState(false)
  const [moveTo, setMoveTo] = useState('')
  const [moveWhy, setMoveWhy] = useState('')
  const toast = useToast()
  const [form, setForm] = useState(null) // null | 'update' | 'resolve'
  const [text, setText] = useState('')
  const [status, setStatus] = useState('in_progress')
  const [busy, setBusy] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [reason, setReason] = useState('')
  const nav = useNavigate()

  if (!d) return <Loading error={error} />

  const max = Math.max(1, ...d.series_4h)
  const o = d.office
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`

  function openForm(kind) {
    setForm(kind)
    setStatus(kind === 'resolve' ? 'resolved' : d.status === 'open' ? 'assigned' : 'in_progress')
    setText(kind === 'resolve' ? 'Work completed and checked on site.' : '')
  }

  async function transfer() {
    setBusy(true)
    try {
      const r = await api.transferIssue(d.id, moveTo, moveWhy.trim())
      toast(r.nodal_alert ? `Transferred. This is transfer ${r.transfers}: the nodal officer is alerted.` : 'Transferred. Logged.')
      setMoving(false)
      setMoveWhy('')
      refreshAll()
      reload()
    } catch (e) {
      toast(e.message, 'err')
    } finally {
      setBusy(false)
    }
  }

  async function send() {
    if (!text.trim()) {
      toast('Write the update first.', 'err')
      return
    }
    setBusy(true)
    try {
      const r = await api.postUpdate(d.id, text.trim(), status)
      toast(`Update sent to ${plural(r.notified_citizens, 'citizen')}.`)
      setForm(null)
      setText('')
      reload()
      refreshAll()
    } catch (e) {
      toast(e.message, 'err')
    } finally {
      setBusy(false)
    }
  }

  async function clearEmergency() {
    if (reason.trim().length < 10) {
      toast('Write why this is not an emergency (at least 10 characters).', 'err')
      return
    }
    setBusy(true)
    try {
      const r = await api.clearEmergency(d.id, reason.trim())
      toast(r.sent_to_review ? 'Not an emergency: sent to review, still urgent (P1). Logged.' : 'Not an emergency: kept urgent (P1) with its office. Logged.')
      setClearing(false)
      setReason('')
      refreshAll()
      if (r.status === 'cleared') nav(r.review_items?.length ? `/review?item=${r.review_items[0]}` : '/review')
      else reload()
    } catch (e) {
      toast(e.message, 'err')
    } finally {
      setBusy(false)
    }
  }

  const canChange = !officer.desk || o?.office_id === officer.desk // a desk changes only its own issues

  return (
    <div className="with-rail">
      <div className="col">
        <Link to="/" className="back">
          <Icon name="arrow_left" size={15} />
          Priority queue
        </Link>
        <div className="row between" style={{ alignItems: 'flex-end' }}>
          <h1 className="h1">
            {d.label}
            {d.place_name ? `, ${d.place_name}` : ', place not given'}
            {d.label_hi && (
              <span className="hi" lang="hi">
                {d.label_hi}
              </span>
            )}
          </h1>
          <span className="mono sm muted">{d.id}</span>
        </div>
        {officer.desk && o?.office_id !== officer.desk && (
          <div className="note other-desk">
            <Icon name="route" size={16} /> This issue belongs to <b>{shortOffice(o) || 'no office yet'}</b>, another
            department. You can read it because it may be connected to one of yours; only its own desk or the district
            grievance cell can update it.
          </div>
        )}
        <div className="meta-line">
          <Pr p={d.priority} title={d.why.join('\n')} />
          {d.emergency && <Chip kind="al" icon="alert">Emergency</Chip>}
          <Chip kind="cy" icon="cluster">{d.member_count} linked</Chip>
          <Chip kind="gy" icon="route">{shortOffice(o)}</Chip>
          <Chip kind="gy" icon="clock">First report {ago(d.created_at)}</Chip>
          {d.vulnerable_count > 0 && (
            <Chip kind="sa" icon="users">
              {d.vulnerable_count} mention vulnerable people
            </Chip>
          )}
          <StatusChip s={d.status} />
          {d.reopened && <Chip kind="sa" icon="alert">Reopened: a citizen says it is not fixed</Chip>}
        </div>
        {d.emergency && (
          <div className="alarm">
            <Icon name="alert" size={22} />
            <div className="grow">
              <b>Emergency: confirm it and act.</b> The citizen was told to call{' '}
              {(d.emergency_contacts || []).map((c) => `${c.number} (${c.label_en})`).join(', ') || '112'} at once. Arzi's alert
              to the duty officer is simulated in this version.
              {!clearing && canChange && (
                <div style={{ marginTop: 8 }}>
                  <button className="btn b-out" onClick={() => setClearing(true)}>
                    Not an emergency…
                  </button>
                </div>
              )}
              {clearing && (
                <div style={{ marginTop: 10 }}>
                  <textarea
                    className="inp"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Why is this not an emergency? For example: called the citizen back, the fire is already out"
                    aria-label="Reason for clearing the emergency"
                    autoFocus
                  />
                  <div className="row wrap gap6" style={{ marginTop: 8 }}>
                    <button className="btn b-out" onClick={() => setClearing(false)}>Cancel</button>
                    <button className="btn b-al" disabled={busy} onClick={clearEmergency}>Clear the emergency</button>
                    <span className="sm">
                      Only a person can do this. It stays urgent (P1), and your reason goes in the audit log, not to the citizen.
                    </span>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
        {d.emergency_cleared && !d.emergency && (
          <div className="note gy" style={{ marginBottom: 12 }}>
            <b>Not an emergency</b>, decided by {d.emergency_cleared.by} ({clock(d.emergency_cleared.at)}): {d.emergency_cleared.reason}
          </div>
        )}

        <div className="card pad" style={{ marginBottom: 14 }}>
          <div className="sec-t">Complaints per 4 hours since the first report</div>
          <div className="chart" role="img" aria-label={`Complaints per 4 hours: ${d.series_4h.join(', ')}`}>
            {d.series_4h.map((v, k) => (
              <div key={k} title={plural(v, 'complaint')}>
                <i
                  style={{
                    height: v ? `${(v / max) * 100}%` : 0,
                    background: k === d.series_4h.length - 1 ? 'var(--saffron)' : undefined,
                  }}
                />
              </div>
            ))}
          </div>
          <div className="row between sm muted" style={{ marginTop: 6 }}>
            <span>{ago(d.members[0]?.created_at || d.created_at)}</span>
            <span>now</span>
          </div>
        </div>

        <div className="card" style={{ marginBottom: 14 }}>
          <div className="row between wrap pad" style={{ paddingBottom: 4 }}>
            <span className="sec-t" style={{ margin: 0 }}>Linked complaints ({d.members.length})</span>
            <span className="sm slate">Text is masked. Contact details open only from the review screen, with a reason.</span>
          </div>
          <table className="tb">
            <thead>
              <tr><th /><th>Language</th><th>What they said</th><th>Where</th><th>When</th><th className="num">Similarity</th></tr>
            </thead>
            <tbody>
              {d.members.map((m, k) => (
                <tr key={m.item_id}>
                  <td style={{ width: 36 }}>
                    <Icon name={CHANNEL_ICON[m.channel] || 'type'} size={18} color={k === d.members.length - 1 ? 'var(--saffron-d)' : 'var(--current-d)'} />
                  </td>
                  <td><Chip>{LANG[m.language] || m.language}</Chip></td>
                  <td><Masked text={m.text_masked} className="clip" /></td>
                  <td className="sm">{m.place_name || '–'}</td>
                  <td className="sm muted" style={{ whiteSpace: 'nowrap' }}>{ago(m.created_at)}</td>
                  <td className="sm num">{m.similarity == null ? 'first' : num(m.similarity)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {d.incidents?.length > 0 && (
          <div style={{ marginBottom: 14 }}>
            <div className="sec-t">Possibly connected to problems in other offices</div>
            <div className="stack">
              {d.incidents.map((inc) => (
                <IncidentCard key={inc.id} inc={inc} onDone={reload} compact />
              ))}
            </div>
          </div>
        )}

        <div className="card pad" style={{ marginBottom: 14 }}>
          <div className="sec-t">How Arzi read each complaint</div>
          {d.members.map((m, k) => (
            <details key={m.item_id} className="evd" open={d.members.length === 1 || k === d.members.length - 1}>
              <summary>
                <span className="mono sm">{m.ticket_no}</span>
                <span className="sum-sep">
                  {m.problem_en}
                  {m.place_name ? `, ${m.place_name}` : ''}
                </span>
                <span className="sum-sep muted">{ago(m.created_at)}</span>
              </summary>
              <EvidenceText text={m.text_masked} ex={m.extraction} place={m.place} safety={m.safety} />
              <Facts ex={m.extraction} place={m.place} safety={m.safety} problem={m.problem_en} asked={m.asked} />
              <Asked asked={m.asked} />
            </details>
          ))}
        </div>

        {d.status !== 'resolved' && !form && canChange && !moving && (
          <button className="btn b-out" style={{ marginBottom: 10 }} onClick={() => setMoving(true)}>
            <Icon name="route" size={15} /> Not our department: transfer…
          </button>
        )}
        {moving && (
          <div className="card pad transfer">
            <div className="sec-t">Transfer to the office it belongs to</div>
            <select className="inp" value={moveTo} onChange={(e) => setMoveTo(e.target.value)} aria-label="Office to transfer to">
              <option value="">Choose the office…</option>
              {offices
                .filter((x) => x.office_id !== o?.office_id)
                .map((x) => (
                  <option key={x.office_id} value={x.office_id}>
                    {x.short_en}
                  </option>
                ))}
            </select>
            <textarea className="inp" style={{ marginTop: 8 }} value={moveWhy} onChange={(e) => setMoveWhy(e.target.value)}
              placeholder="Why it belongs there, for example: the pipe is under a national highway" aria-label="Reason for the transfer" />
            <div className="row wrap gap6" style={{ marginTop: 8 }}>
              <button className="btn b-out" onClick={() => setMoving(false)}>Cancel</button>
              <button className="btn b-pri" disabled={busy || !moveTo || moveWhy.trim().length < 10} onClick={transfer}>Transfer</button>
              <span className="sm slate">Logged; the citizens are told; two transfers alert the nodal officer.</span>
            </div>
          </div>
        )}
        {d.status !== 'resolved' && !form && canChange && (
          <div className="row wrap gap6">
            <button className="btn b-pri" onClick={() => openForm('update')}>
              <Icon name="bell" size={16} />
              Post update to all {plural(d.member_count, 'citizen')}
            </button>
            <button className="btn b-out" onClick={() => openForm('resolve')}>
              <Icon name="check" size={16} />
              Mark resolved
            </button>
          </div>
        )}
        {d.status === 'resolved' && <div className="note cy">Resolved. Every linked citizen was sent a message (simulated for now).</div>}

        {form && (
          <div className="card pad">
            <div className="sec-t">{form === 'resolve' ? 'Resolve this issue' : 'One update for every linked citizen'}</div>
            <textarea
              className="inp"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="For example: Team assigned, pump repair by this evening"
              aria-label="Update text"
              autoFocus
            />
            <div className="row wrap gap6" style={{ marginTop: 10 }}>
              {['assigned', 'in_progress', 'resolved'].map((s) => (
                <button key={s} className={`chip c-gy ${status === s ? 'on' : ''}`} onClick={() => setStatus(s)}>
                  {STATUS[s][0]}
                </button>
              ))}
              <div className="grow" />
              <button className="btn b-out" onClick={() => setForm(null)}>Cancel</button>
              <button className="btn b-pri" disabled={busy} onClick={send}>
                <Icon name="send" size={15} />
                {busy ? 'Sending' : `Send to ${d.member_count}`}
              </button>
            </div>
            <p className="sm slate" style={{ margin: '10px 0 0' }}>
              Citizens get it as a Hindi SMS (simulated for now), and it is added to each ticket's tracking timeline.
            </p>
          </div>
        )}
      </div>

      <aside className="rail">
        <div className="card pad">
          <div className="sec-t">Why this priority</div>
          {d.raised_by_reports && (
            <div className="note sa" style={{ marginBottom: 8 }}>
              Raised one level because {d.member_count} people reported it. On its own it is {d.own_priority}, so it never goes
              ahead of an issue that is {d.priority} on its own.
            </div>
          )}
          {d.raised_by_age > 0 && (
            <div className="note sa" style={{ marginBottom: 8 }}>
              {d.age_reason}. On time it would be {d.priority_before_age}.
            </div>
          )}
          {d.why.length === 0 && <div className="sm slate">No rule or signal raised it.</div>}
          <ul className="why">
            {d.why.map((w, k) => (
              <li key={k} className={/^Not an emergency/.test(w) ? 'muted' : /^(Safety rule|Urgent risk|Danger to people|The citizen said someone)/.test(w) ? 'alarm-t' : ''}>
                {w}
              </li>
            ))}
          </ul>
        </div>

        <Checks checks={d.checks} />
        <RuleCard rule={d.rule} />

        <div className="card pad">
          <div className="sec-t">Why these are linked</div>
          <div className="kv">
            <div><span>Category</span><b>{d.why_linked.category}</b></div>
            <div><span>Place</span><b>{d.why_linked.place}</b></div>
            <div><span>Meaning</span><b>{d.why_linked.meaning}</b></div>
            <div><span>Time</span><b>{d.why_linked.time}</b></div>
          </div>
          {d.personal_case && (
            <div className="note gy" style={{ marginTop: 10 }}>
              A person's own case (such as their pension). It is never merged with other people's cases, because two
              of them are not the same problem.
            </div>
          )}
          {d.why_linked.kept_apart?.length > 0 && (
            <div className="note gy" style={{ marginTop: 10 }}>
              <b>Kept apart:</b>{' '}
              {d.why_linked.kept_apart.map((k, n) => (
                <span key={k.id}>
                  {n > 0 && ', '}
                  <Link to={`/issues/${k.id}`} style={{ textDecoration: 'underline' }}>{k.label}</Link> ({k.member_count})
                </span>
              ))}
              . Same area, different problem, so it has its own issue.
            </div>
          )}
        </div>

        <div className="card pad">
          <div className="sec-t">Office</div>
          <div className="t1">{o?.name_en || 'Not assigned'}</div>
          {o?.name_hi && <div className="sm slate">{o.name_hi}</div>}
          <div className="kv" style={{ marginTop: 8 }}>
            {o?.department && <div><span>Department</span><b>{o.department}</b></div>}
            {o?.helpline && <div><span>Helpline</span><b>{o.helpline}</b></div>}
            <div><span>Area</span><b>{AREA[d.area_type] || 'Not given'}</b></div>
            <div>
              <span>Time limit</span>
              <b className={d.sla_hours_left != null && d.sla_hours_left < 48 ? 'saffron' : ''}>
                {d.sla_hours_left == null ? '–' : d.sla_hours_left < 0 ? 'Overdue' : `${hoursLabel(d.sla_hours_left)} left`}
              </b>
            </div>
            {d.eta && (
              <div>
                <span>Similar issues took</span>
                <b>
                  {d.eta.typical_hours == null
                    ? 'Not enough data'
                    : d.eta.low_hours != null && d.eta.high_hours != null
                      ? `${hoursLabel(d.eta.low_hours)} to ${hoursLabel(d.eta.high_hours)}`
                      : `half within ${hoursLabel(d.eta.typical_hours)}`}
                </b>
              </div>
            )}
          </div>
          {d.eta && d.eta.typical_hours != null && (
            <div className="sm slate" style={{ marginTop: 6 }}>
              Middle half of {d.eta.cases} issues at this office ({d.eta.basis}, last {d.eta.window_days} days; {d.eta.resolved} resolved,
              the rest counted as still open){d.eta.synthetic ? '; synthetic demo data' : ''}.
            </div>
          )}
          <div className={`note ${o?.verified ? 'cy' : 'sa'}`} style={{ marginTop: 8 }}>
            {o?.verified ? 'Office confirmed from a public source.' : 'Not yet confirmed from a public source.'}
          </div>
          {o?.note && <div className="sm slate" style={{ marginTop: 6 }}>Still to confirm: {o.note}</div>}
          {o?.source && (
            <details className="sm slate" style={{ marginTop: 6 }}>
              <summary style={{ cursor: 'pointer' }}>Where this was checked</summary>
              <div style={{ marginTop: 4 }}>{o.source}</div>
            </details>
          )}
        </div>

        {d.feedback && (d.feedback.fixed > 0 || d.feedback.not_fixed > 0) && (
          <div className="card pad">
            <div className="sec-t">Citizen feedback after resolving</div>
            <div className="kv">
              <div><span>Said it is fixed</span><b>{d.feedback.fixed}</b></div>
              <div><span>Said it is not fixed</span><b className={d.feedback.not_fixed ? 'saffron' : ''}>{d.feedback.not_fixed}</b></div>
            </div>
            {d.feedback.comments.map((c, k) => (
              <div key={k} className="rvi">
                <Masked text={c.text} />
                <div className="sm muted" style={{ marginTop: 4 }}>{c.resolved ? 'Fixed' : 'Not fixed'}, {clock(c.at)}</div>
              </div>
            ))}
          </div>
        )}

        <div className="card pad">
          <div className="sec-t">Updates sent</div>
          {d.updates.length === 0 && <div className="sm slate">No updates yet. Each ticket's tracking timeline shows "sent to the office".</div>}
          {d.updates.map((u, k) => (
            <div key={k} className={k ? 'rvi' : ''}>
              <div className="row between">
                <StatusChip s={u.status} />
                <span className="sm muted">{clock(u.at)}</span>
              </div>
              <div style={{ marginTop: 6 }}>{u.text}</div>
              <div className="sm muted">{u.officer}</div>
            </div>
          ))}
        </div>
      </aside>
    </div>
  )
}
