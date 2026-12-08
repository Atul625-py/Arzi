import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useData } from '../data.js'
import { Icon } from '../icons.jsx'
import { Chip, Conf, Loading, Pr, StatusChip } from '../ui.jsx'
import { AREA, hoursLabel, num, pct, shortOffice } from '../format.js'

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
  const pending = review.data || []

  return (
    <div className="with-rail">
      <div className="col">
        <h1 className="h1">Priority queue{d.desk ? `: ${d.desk.short_en}` : ''}</h1>
        <p className="sub">
          Issues first. Complaints about the same problem are grouped, so you act once.
          {d.desk && ` This desk sees ${d.desk.short_en}'s issues only; the district grievance cell sees every office.`}
        </p>

        <div className="stats">
          <div><b>{d.stats.complaints_24h}</b>complaints in 24 h</div>
          <div><b>{d.stats.open_issues}</b>{d.desk ? 'open issues at this desk' : 'open issues'}</div>
          <div><b>{pct(d.stats.joined_existing_share)}</b>joined an existing issue</div>
          <div><b>{d.stats.awaiting_review}</b>awaiting review</div>
          <div className={d.stats.near_sla ? 'warn' : ''}><b>{d.stats.near_sla}</b>due within 2 days</div>
        </div>

        {emergencies.map((e) => (
          <div className="alarm" key={e.id}>
            <Icon name="alert" size={22} />
            <div className="grow">
              <b>Emergency: {e.label}{e.place_name ? `, ${e.place_name}` : ', place not given'}.</b> The duty officer has been alerted; a person must
              confirm it. {e.why[0] && <span className="sm">({e.why[0]})</span>}
            </div>
            <Link className="btn b-al b-sm" to={`/issues/${e.id}`}>Open</Link>
          </div>
        ))}
        {(d.emergencies_without_place || []).map((e) => (
          <div className="alarm" key={`np-${e.item_id}`}>
            <Icon name="alert" size={22} />
            <div className="grow">
              <b>Emergency not yet linked to an issue: {e.summary_en}</b> <span className="mono sm">{e.ticket_no}</span>. The duty
              officer has been alerted; restart the server to link it.
            </div>
          </div>
        ))}

        <div className="row between wrap" style={{ margin: '4px 0 12px' }}>
          <div className="row wrap gap6">
            <button className={`chip c-gy ${cat === 'all' ? 'on' : ''}`} onClick={() => setCat('all')}>
              All {d.issues.length}
            </button>
            {cats.map(([id, c]) => (
              <button key={id} className={`chip c-gy ${cat === id ? 'on' : ''}`} onClick={() => setCat(id)}>
                {c.label} {c.n}
              </button>
            ))}
          </div>
          <label className="search">
            <Icon name="search" size={16} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search issues, places, offices" aria-label="Search" />
          </label>
        </div>

        <div className="card">
          {rows.length === 0 ? (
            <div className="empty">{d.issues.length ? 'No open issues match.' : 'No open issues. Load the demo complaints from Demo tools.'}</div>
          ) : (
            <table className="tb click">
              <thead>
                <tr>
                  <th>Priority</th><th>Issue</th><th>Place</th><th>Office</th><th>Linked</th><th>How sure</th><th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((i) => (
                  <tr key={i.id} className={i.emergency ? 'em' : ''} onClick={() => nav(`/issues/${i.id}`)}>
                    <td>
                      <Pr p={i.priority} title={i.why.join('\n')} />
                      {i.raised_by_reports && (
                        <div className="sm muted nw" title={`Raised one level by ${i.member_count} reports; ${i.own_priority} on its own`}>
                          ↑ {i.member_count} reports
                        </div>
                      )}
                    </td>
                    <td>
                      <div className="t1">{i.label}</div>
                      <div className="id">{i.id}</div>
                      {i.incident && (
                        <div style={{ marginTop: 3 }} title={`${i.incident.label_en} (${i.incident.status === 'confirmed' ? 'confirmed' : 'suggested'})`}>
                          <Chip kind={i.incident.status === 'confirmed' ? 'cy' : 'sa'} icon="layers">
                            {i.incident.status === 'confirmed' ? 'Part of an incident' : 'Possibly connected'}
                          </Chip>
                        </div>
                      )}
                    </td>
                    <td>
                      {i.place_name || 'Place not given'}
                      <div className="sm muted">{AREA[i.area_type] || ''}</div>
                    </td>
                    <td>
                      <span className="row gap6">
                        {shortOffice(i.office)}
                        {i.office?.verified && (
                          <span title="Office confirmed from a public source" style={{ display: 'inline-flex' }}>
                            <Icon name="check" size={14} color="var(--resolve)" />
                          </span>
                        )}
                      </span>
                    </td>
                    <td>
                      <span className="row gap6">
                        <Icon name="cluster" size={15} color="var(--current-d)" />
                        <b>{i.member_count}</b>
                      </span>
                    </td>
                    <td>
                      <div className="sm nw">{i.route_confidence == null ? '–' : i.route_confidence >= 0.5 ? 'Signals agree' : 'A person checked'}</div>
                      <Conf v={i.route_confidence} />
                    </td>
                    <td>
                      <StatusChip s={i.status} />
                      {i.reopened && (
                        <div style={{ marginTop: 4 }}>
                          <Chip kind="sa">Reopened by a citizen</Chip>
                        </div>
                      )}
                      <div className="sm muted nw" style={{ marginTop: 3 }}>open {hoursLabel(i.age_hours)}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <aside className="rail">
        <div className="card rv" style={pending.length ? { borderColor: '#f5c98e' } : undefined}>
          <div className="row between">
            <span className="sec-t" style={{ margin: 0 }}>Needs your review</span>
            <Chip kind={pending.length ? 'sa' : 'ok'}>{pending.length ? `${pending.length} waiting` : 'All clear'}</Chip>
          </div>
          {pending.slice(0, 3).map((it) => (
            <div key={it.item_id} className="rvi">
              <div className="rv-t">
                {it.label}
                {it.place?.name ? `, ${it.place.name}` : ''}
              </div>
              <div className="rv-d">{it.reason}</div>
              <div className="rv-a">
                <span className="mono sm saffron">conf {num(it.confidence)}</span>
                <Link className="btn b-sa b-sm" to={`/review?item=${it.item_id}`}>Review</Link>
              </div>
            </div>
          ))}
          {pending.length > 3 && (
            <div className="rvi">
              <Link className="sm t1" to="/review">See all {pending.length}</Link>
            </div>
          )}
          {!pending.length && <div className="rv-d" style={{ marginTop: 8 }}>Every complaint has been routed.</div>}
        </div>
        <div className="card rv navy">
          <div className="sec-t">Why this order</div>
          <div className="rv-d">
            {d.order_rule} Rules set the floor; the AI can raise a priority, never lower it.
          </div>
        </div>
      </aside>
    </div>
  )
}
