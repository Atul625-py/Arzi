import { Link, Navigate } from 'react-router-dom'
import { useT } from '../i18n.js'
import { useApp } from '../state.js'
import { Icon } from '../ui.jsx'
import Relief from './Relief.jsx'

export default function Done() {
  const { t, lang } = useT()
  const app = useApp()
  const ack = app.ack
  if (!ack) return <Navigate to="/" replace />
  const others = Math.max(0, ...ack.items.map((i) => i.others_reported || 0))
  const officeName = (o) => (lang === 'hi' ? o.name_hi : o.name_en)

  return (
    <div className="screen done">
      <div className="tick">
        <Icon name="check" size={40} color="#23A873" sw={2.6} />
      </div>
      <h1 className="h1 center">{t.filed}</h1>
      <p className="ticket">{ack.ticket_no}</p>
      {ack.items.map((it) => (
        <p key={it.item_id} className="center sub">
          {ack.items.length > 1 && <b>{lang === 'hi' ? it.problem_hi : it.problem_en}: </b>}
          {it.status === 'needs_review' || !it.office ? t.toReview : t.sentTo(officeName(it.office))}
        </p>
      ))}

      {others > 0 && (
        <div className="card cluster">
          <Icon name="cluster" size={22} color="var(--current-d)" />
          <p>{t.others(others)}</p>
        </div>
      )}

      {ack.items.map((it) => (
        <Relief key={`r${it.item_id}`} relief={it.relief} />
      ))}

      <div className="card code">
        <span className="small muted">{t.code}</span>
        <b className="mono">{ack.track_key}</b>
        <span className="small muted">{t.codeNote}</span>
      </div>

      {ack.message_hi && (
        <section>
          <h2 className="sec">{t.smsTitle}</h2>
          <p className="sms">{ack.message_hi}</p>
        </section>
      )}

      <div className="grow" />
      <div className="bottom">
        <Link className="btn primary" to={`/t/${ack.ticket_no}?k=${ack.track_key}`}>
          {t.seeStatus}
        </Link>
        <Link className="btn outline" to="/" onClick={() => app.reset()}>
          {t.newComplaint}
        </Link>
      </div>
    </div>
  )
}
