import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useData } from '../data.js'
import { Icon } from '../icons.jsx'
import { Loading, Pr, StatusChip } from '../ui.jsx'
import { AREA, hoursLabel, pct, shortOffice } from '../format.js'

// A plain-language count: "1 issue", "3 issues", "none".
const count = (n, one, many) => (n === 1 ? `1 ${one}` : `${n} ${many}`)

export default function Queue() {
  const { queue, review } = useData()
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const [cat, setCat] = useState('all')
  const d = queue.data

  const cats = useMemo(() => {
    const m = new Map()
    for (const i of d?.issues || []) m.set(i.category, { label: i.category_label, n: (m.get(i.category)?.n || 0) + 1 })
    return [...m.entries()]
  }, [d])

  if (!d) return <Loading error={queue.error} />

  const needle = q.trim().toLowerCase()
  const rows = d.issues.filter(
    (i) =>
      (cat === 'all' || i.category === cat) &&
      (!needle ||
        [i.label, i.place_name, i.id, i.category_label, i.office?.short_en, i.office?.name_en].some((v) =>
          (v || '').toLowerCase().includes(needle),
        )),
  )
  const emergencies = d.issues.filter((i) => i.emergency)
  const overdue = d.issues.filter((i) => i.sla_hours_left != null && i.sla_hours_left < 0).length
  const pending = review.data || []
  const s = d.stats

  return (
    <div className="with-rail">
      <div className="col">
        <h1 className="h1">
          Priority queue{d.desk ? `: ${d.desk.short_en}` : ''}
          <span className="hi" lang="hi">प्राथमिकता सूची</span>
        </h1>

        {/* the day in a few sentences, the way a register is read, instead of a row of boxes */}
        <p className="stats">
          <b>{s.open_issues}</b> open {s.open_issues === 1 ? 'issue' : 'issues'}
          {d.desk ? ' at this desk' : ''}, from <b>{s.complaints_24h}</b> complaints in the last 24 hours; <b>{pct(s.joined_existing_share)}</b>{' '}
          of those joined an issue already open.{' '}
          {s.awaiting_review ? (
            <>
              <b className="act">{s.awaiting_review}</b> {s.awaiting_review === 1 ? 'complaint waits' : 'complaints wait'} for a person
            </>
          ) : (
            'No complaint waits for a person'
          )}
          {overdue ? (
            <>
              , and <b className="act">{overdue}</b> {overdue === 1 ? 'issue is' : 'issues are'} past the time limit.
            </>
          ) : (
            '.'
          )}{' '}
          {s.near_sla ? (
            <>
              <b className="act">{s.near_sla}</b> {s.near_sla === 1 ? 'is' : 'are'} due within two days.
            </>
          ) : (
            'None is due within two days.'
          )}
        </p>
        {d.desk && (
          <p className="sub" style={{ marginTop: -10, marginBottom: 20 }}>
            This desk sees {d.desk.short_en}'s issues only; the district grievance cell sees every office.
          </p>
        )}

        {emergencies.map((e) => (
          <div className="alarm" key={e.id}>
            <Icon name="alert" size={20} />
            <div className="grow">
              <b>
                Emergency: {e.label}
                {e.place_name ? `, ${e.place_name}` : ', place not given'}.
              </b>{' '}
              The duty officer has been alerted; a person must confirm it.{' '}
              {e.why[0] && <span className="sm slate">({e.why[0]})</span>}
            </div>
            <Link className="btn b-al b-sm" to={`/issues/${e.id}`}>
              Open
            </Link>
          </div>
        ))}
        {(d.emergencies_without_place || []).map((e) => (
          <div className="alarm" key={`np-${e.item_id}`}>
            <Icon name="alert" size={20} />
            <div className="grow">
              <b>Emergency not yet linked to an issue: {e.summary_en}</b> <span className="mono sm">{e.ticket_no}</span>. The duty
              officer has been alerted; restart the server to link it.
            </div>
          </div>
        ))}

        <div style={{ margin: '24px 0 0' }}>
          <div className="tabs" role="tablist" aria-label="Problem type">
            <button className={`chip ${cat === 'all' ? 'on' : ''}`} onClick={() => setCat('all')} role="tab" aria-selected={cat === 'all'}>
              All<span className="n">{d.issues.length}</span>
            </button>
            {cats.map(([id, c]) => (
              <button key={id} className={`chip ${cat === id ? 'on' : ''}`} onClick={() => setCat(id)} role="tab" aria-selected={cat === id}>
                {c.label}
                <span className="n">{c.n}</span>
              </button>
            ))}
          </div>
          <div className="row between" style={{ margin: '14px 0 4px' }}>
            <span className="sm slate">
              {rows.length === d.issues.length ? `${rows.length} issues, most urgent first` : `${rows.length} of ${d.issues.length} issues`}
            </span>
            <label className="search">
              <Icon name="search" size={15} />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search issues, places, offices" aria-label="Search" />
            </label>
          </div>
        </div>

        <div className="card register">
          {rows.length === 0 ? (
            <div className="empty">{d.issues.length ? 'No open issue matches.' : 'No open issues. File the demo complaints from Demo tools.'}</div>
          ) : (
            <table className="tb click">
              <thead>
                <tr>
                  <th>Priority</th>
                  <th>Issue</th>
                  <th>Place</th>
                  <th>Office</th>
                  <th className="num">Linked</th>
                  <th>Checks</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((i) => (
                  <tr
                    key={i.id}
                    className={i.emergency ? 'em' : ''}
                    onClick={() => nav(`/issues/${i.id}`)}
                    onKeyDown={(ev) => ev.key === 'Enter' && nav(`/issues/${i.id}`)}
                    tabIndex={0}
                  >
                    <td>
                      <Pr p={i.priority} title={i.why.join('\n')} />
                      {i.raised_by_age > 0 && (
                        <span className="raise age" title={i.age_reason}>
                          past time limit
                        </span>
                      )}
                      {i.raised_by_reports && (
                        <span className="raise" title={`Raised one level by ${i.member_count} reports; ${i.own_priority} on its own`}>
                          {i.member_count} reports
                        </span>
                      )}
                    </td>
                    <td>
                      <div className="t1">{i.label}</div>
                      <div className="id">{i.id}</div>
                      {i.incident && (
                        <div className="meta" title={`${i.incident.label_en} (${i.incident.status === 'confirmed' ? 'confirmed' : 'suggested'})`}>
                          <span className={`chip ${i.incident.status === 'confirmed' ? 'c-cy' : 'c-sa'}`}>
                            {i.incident.status === 'confirmed' ? 'Part of an incident' : 'Possibly connected'}
                          </span>
                        </div>
                      )}
                    </td>
                    <td>
                      {i.place_name || <span className="muted">Place not given</span>}
                      <div className="meta">{AREA[i.area_type] || ''}</div>
                    </td>
                    <td>
                      <OfficeName name={shortOffice(i.office)} verified={i.office?.verified} />
                    </td>
                    <td className="num">{i.member_count}</td>
                    <td className="nw">
                      {i.route_confidence == null ? (
                        <span className="muted">–</span>
                      ) : i.route_confidence >= 0.999 ? (
                        <span className="slate">All passed</span>
                      ) : (
                        <span className="slate">A person checked</span>
                      )}
                    </td>
                    <td>
                      <StatusChip s={i.status} />
                      {i.reopened && <div className="meta saffron nw">Reopened by a citizen</div>}
                      <div className="meta nw">open {hoursLabel(i.age_hours)}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <aside className="rail">
        <div className="card rv">
          <div className="row between" style={{ alignItems: 'baseline' }}>
            <span className="sec-t" style={{ margin: 0 }}>
              Waiting for a person
            </span>
            <span className={pending.length ? 'saffron sm' : 'slate sm'}>{pending.length ? pending.length : 'none'}</span>
          </div>
          {pending.slice(0, 3).map((it) => (
            <div key={it.item_id} className="rvi">
              <div className="rv-t">
                {it.label}
                {it.place?.name ? `, ${it.place.name}` : ''}
              </div>
              <div className="rv-d">{it.reason}</div>
              <div className="rv-a">
                <span className="sm muted">
                  {it.status === 'emergency' ? 'Emergency' : 'Needs the right office'}
                </span>
                <Link className="btn b-out b-sm" to={`/review?item=${it.item_id}`}>
                  Review
                </Link>
              </div>
            </div>
          ))}
          {pending.length > 3 && (
            <div className="rvi">
              <Link className="sm t1" to="/review">
                See all {pending.length}
              </Link>
            </div>
          )}
          {!pending.length && (
            <div className="rv-d" style={{ marginTop: 8 }}>
              Every complaint has been routed.
            </div>
          )}
        </div>
        <div className="card rv">
          <div className="sec-t">How the queue is ordered</div>
          <div className="rv-d">
            {d.order_rule} Rules set the floor; the AI can raise a priority, never lower it.
          </div>
        </div>
      </aside>
    </div>
  )
}

// The tick travels with the last word of the office name, so it never wraps onto a line by itself.
function OfficeName({ name, verified }) {
  if (!verified || !name) return name || null
  const cut = name.lastIndexOf(' ')
  const head = cut > 0 ? name.slice(0, cut + 1) : ''
  const last = cut > 0 ? name.slice(cut + 1) : name
  return (
    <>
      {head}
      <span className="nw">
        {last}
        <span className="leaf-tick" title="Office confirmed from a public source"> ✓</span>
      </span>
    </>
  )
}
