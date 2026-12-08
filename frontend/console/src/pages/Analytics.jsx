import { useState } from 'react'
import { api } from '../api.js'
import { useData } from '../data.js'
import { usePoll } from '../hooks.js'
import { Loading } from '../ui.jsx'

// v0.5: how each office is doing, for the district nodal officer (a desk sees its own office)
export default function Analytics() {
  const { officer } = useData()
  const [days, setDays] = useState(14)
  const { data, error } = usePoll(() => api.analytics(days), [days, officer.desk], 15000)
  if (!data) return <Loading error={error} />
  const peak = Math.max(1, ...data.daily.map((d) => d.complaints))
  return (
    <div>
      <h1 className="h1">
        Analytics{data.desk ? `: ${data.desk.short_en}` : ''}
        <span className="hi" lang="hi">आँकड़े</span>
      </h1>
      <p className="stats">
        <b>{data.totals.open}</b> open {data.totals.open === 1 ? 'issue' : 'issues'}
        {data.totals.overdue ? <>, <b className="act">{data.totals.overdue}</b> past the time limit</> : ', none past the time limit'}.{' '}
        <b>{data.totals.resolved_7d}</b> resolved in the last 7 days, and <b>{data.totals.transfers}</b>{' '}
        {data.totals.transfers === 1 ? 'transfer' : 'transfers'} between offices so far.
      </p>
      <div className="card pad" style={{ marginBottom: 16 }}>
        <div className="row between">
          <div className="sec-t">Complaints per day</div>
          <div className="row gap6">
            {[7, 14, 30].map((n) => (
              <button key={n} className={`chip c-gy ${days === n ? 'on' : ''}`} onClick={() => setDays(n)}>{n} days</button>
            ))}
          </div>
        </div>
        <div className="bars" role="img" aria-label={`Complaints per day over ${days} days`}>
          {data.daily.map((d) => (
            <div key={d.date} className="bar-col" title={`${d.date}: ${d.complaints}`}>
              <div className="bar" style={{ height: `${(100 * d.complaints) / peak}%` }} />
              <span className="bar-n">{d.complaints || ''}</span>
            </div>
          ))}
        </div>
        <div className="row between sm muted"><span>{data.daily[0]?.date}</span><span>{data.daily[data.daily.length - 1]?.date}</span></div>
      </div>
      <table className="tb card" style={{ marginBottom: 16 }}>
        <thead>
          <tr><th>Office</th><th className="num">Open</th><th className="num">Past time limit</th><th className="num">Resolved, 7 days</th><th className="num">Median hours to resolve</th><th className="num">Reopened</th><th className="num">Transfers in / out</th></tr>
        </thead>
        <tbody>
          {data.offices.map((r) => (
            <tr key={r.office_id || '-'}>
              <td>{r.office}</td>
              <td className="num">{r.open}</td>
              <td className={`num ${r.overdue ? 'warn' : ''}`}>{r.overdue}</td>
              <td className="num">{r.resolved_7d}</td>
              <td className="num">{r.median_hours_to_resolve ?? '–'}</td>
              <td className="num">{r.reopened}</td>
              <td className="num">{r.transfers_in} / {r.transfers_out}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row wrap gap16">
        <TopList title="Most common problems" rows={data.top_problems} />
        <TopList title="Places with most open complaints" rows={data.top_places} />
      </div>
    </div>
  )
}

function TopList({ title, rows }) {
  return (
    <div className="card pad" style={{ flex: '1 1 320px' }}>
      <div className="sec-t">{title}</div>
      <ol className="toplist">
        {rows.map((r) => (
          <li key={r.label}><span>{r.label}</span><b>{r.count}</b></li>
        ))}
      </ol>
    </div>
  )
}
