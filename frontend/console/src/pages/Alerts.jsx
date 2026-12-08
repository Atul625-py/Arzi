import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useData } from '../data.js'
import { usePoll } from '../hooks.js'
import { Chip, Empty, Loading, Pr } from '../ui.jsx'

// v0.5: what the district nodal officer should look at now
const KIND = {
  transfers: ['Moved between departments', 'al'],
  overdue: ['Past its time limit', 'sa'],
  reopened: ['Reopened by citizens', 'sa'],
  due_soon: ['Urgent, due within a day', 'gy'],
  likely_late: ['Likely to miss its time limit', 'gy'],
}

export default function Alerts() {
  const { officer } = useData()
  const { data, error } = usePoll(api.alerts, [officer.desk], 5000)
  if (!data) return <Loading error={error} />
  return (
    <div>
      <h1 className="h1">
        Alerts for the nodal officer
        <span className="hi" lang="hi">चेतावनियाँ</span>
      </h1>
      <p className="sub" style={{ maxWidth: 780 }}>
        Complaints moved between departments twice or more, past their time limit, urgent and due within a day, or reopened
        by citizens. {data.note}
      </p>
      <div className="row wrap gap6" style={{ margin: '12px 0' }}>
        {Object.entries(KIND).map(([k, [label, kind]]) => (
          <Chip key={k} kind={data.counts[k] ? kind : 'gy'}>
            {label}: {data.counts[k] || 0}
          </Chip>
        ))}
      </div>
      {data.alerts.length === 0 ? (
        <div className="card">
          <Empty title="Nothing needs the nodal officer now">No issue is bouncing between offices, overdue or reopened.</Empty>
        </div>
      ) : (
        <table className="tb card">
          <thead>
            <tr><th>Alert</th><th>Issue</th><th>Place</th><th>Office now</th><th>Priority</th></tr>
          </thead>
          <tbody>
            {data.alerts.map((a) => (
              <tr key={a.issue_id + a.kind} className={`alert-${a.kind}`}>
                <td>
                  <Chip kind={(KIND[a.kind] || ['', 'gy'])[1]}>{(KIND[a.kind] || [a.kind])[0]}</Chip>
                  <div className="sm" style={{ marginTop: 4 }}>{a.text}</div>
                </td>
                <td>
                  <Link to={`/issues/${a.issue_id}`} style={{ textDecoration: 'underline' }}>{a.label}</Link>
                  <div className="id">{a.issue_id}</div>
                </td>
                <td className="sm">{a.place_name || '–'}</td>
                <td className="sm">{a.office || 'No office yet'}</td>
                <td><Pr p={a.priority} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
