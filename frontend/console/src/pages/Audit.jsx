import { api } from '../api.js'
import { usePoll } from '../hooks.js'
import { Icon } from '../icons.jsx'
import { Loading } from '../ui.jsx'
import { clock } from '../format.js'

const ACTIONS = {
  draft_created: 'Complaint received',
  draft_answered: 'Citizen answered a question',
  complaint_filed: 'Complaint filed',
  item_filed: 'Problem routed or queued',
  duty_officer_alerted: 'Duty officer alerted',
  review_route: 'Reviewer chose the office',
  review_reroute: 'Officer re-routed',
  review_split: 'Reviewer split the complaint',
  review_ask: 'Question sent to the citizen',
  issue_update: 'Update sent to citizens',
  pii_viewed: 'Contact details viewed',
  contact_added: 'Citizen added a phone number',
  citizen_feedback: 'Citizen said whether it was fixed',
  draft_question_answered: "Citizen answered Arzi's question",
  emergency_cleared: 'Officer cleared an emergency',
  emergency_linked: 'Emergency linked to an issue',
  vault_minimised: 'Unneeded identifiers deleted',
  contact_deleted: 'Phone number deleted (retention)',
  incident_suggested: 'Connected problems suggested',
  incident_grew: 'Another problem joined a suggestion',
  incident_confirmed: 'Officer confirmed connected problems',
  incident_rejected: 'Officer marked problems not related',
}

function details(d) {
  return Object.entries(d || {})
    .filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${Array.isArray(v) ? v.join(', ') : typeof v === 'object' ? JSON.stringify(v) : v}`)
    .join('; ')
}

// Draft ids are long UUIDs; the first block is enough to tell them apart on screen (the full id is in the tooltip).
function shortObject(o) {
  const m = /^(\w+):([0-9a-f]{8})-[0-9a-f-]{27}$/.exec(o || '')
  return m ? `${m[1]}:${m[2]}…` : o
}

export default function Audit() {
  const { data, error } = usePoll(() => api.audit(150), [], 10000)
  if (!data) return <Loading error={error} />
  return (
    <div>
      <div className="row between wrap" style={{ alignItems: 'flex-end' }}>
        <div>
          <h1 className="h1">
            Audit log
            <span className="hi" lang="hi">कार्रवाई का रिकॉर्ड</span>
          </h1>
          <p className="sub">
            Every complaint, routing decision, update and view of personal data, newest first. Each entry carries the previous entry's hash,
            so changing an old entry breaks the chain.
          </p>
        </div>
        <span className={`chip ${data.chain_ok ? 'c-ok' : 'c-al'}`} style={{ padding: '6px 12px' }}>
          <Icon name={data.chain_ok ? 'shield' : 'alert'} size={14} />
          {data.chain_ok ? 'Hash chain verified' : 'Hash chain broken'}
        </span>
      </div>
      <div className="card" style={{ marginTop: 18 }}>
        <table className="tb">
          <thead>
            <tr><th>Time</th><th>Who</th><th>What</th><th>Object</th><th>Details</th></tr>
          </thead>
          <tbody>
            {data.entries.map((e) => (
              <tr key={e.id} className={e.action === 'pii_viewed' ? 'pii' : ''}>
                <td className="sm slate" style={{ whiteSpace: 'nowrap' }}>{clock(e.ts)}</td>
                <td className="nw">{e.actor}</td>
                <td className="nw">
                  {e.action === 'pii_viewed' && <Icon name="eye" size={14} color="#9a5305" style={{ marginRight: 6, verticalAlign: -2 }} />}
                  {ACTIONS[e.action] || e.action.replace(/_/g, ' ')}
                </td>
                <td className="mono sm nw" title={e.object}>{shortObject(e.object)}</td>
                <td className="sm slate">{details(e.details)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
