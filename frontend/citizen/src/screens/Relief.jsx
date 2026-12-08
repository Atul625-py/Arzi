import { useT } from '../i18n.js'
import { Icon } from '../ui.jsx'

// v0.6: what can help while the citizen waits. Only what is already theirs or public: the officer's latest update on
// their own issue, how long similar complaints took, the office's helpline, and the same problem fixed nearby (the
// officer's closing note, never another citizen's words). Shown after filing, never instead of it.
export function span(t, h) {
  if (h == null) return '?'
  return h < 36 ? t.hours(Math.max(1, Math.round(h))) : t.days(Math.round(h / 24))
}

export default function Relief({ relief, showUpdate = true }) {
  const { t, lang } = useT()
  if (!relief) return null
  const { latest_update: upd, eta, helpline, fixed_nearby: near = [] } = relief
  if (!upd && !eta && !helpline && near.length === 0) return null
  return (
    <section className="card relief">
      <h2 className="sec cy">
        <Icon name="clock" size={16} /> {t.reliefTitle}
      </h2>
      {showUpdate && upd && (
        <div className="relief-row">
          <span className="small muted">{t.latestUpdate}</span>
          <p>{upd.text}</p>
        </div>
      )}
      {eta && (
        <div className="relief-row">
          {eta.typical_hours != null ? (
            <>
              <b>
                {eta.low_hours != null && eta.high_hours != null
                  ? t.etaRange(span(t, eta.low_hours), span(t, eta.high_hours))
                  : t.etaAbout(span(t, eta.typical_hours))}
              </b>
              <span className="small muted block">
                {t.etaBasis(eta.cases, eta.resolved)}
                {eta.synthetic ? ` ${t.synthetic}` : ''}
              </span>
            </>
          ) : (
            <span className="small muted block">{t.etaNone}</span>
          )}
          {eta.time_limit_days != null && <span className="small block">{t.timeLimit(eta.time_limit_days)}</span>}
        </div>
      )}
      {helpline && (
        <div className="relief-row">
          <a className="tel" href={`tel:${helpline.number}`}>
            <Icon name="phone" size={16} /> {t.helpline(lang === 'hi' ? helpline.office_hi || helpline.office_en : helpline.office_en, helpline.number)}
          </a>
        </div>
      )}
      {near.length > 0 && (
        <div className="relief-row">
          <span className="small muted">{t.fixedNearby}</span>
          <ul className="near">
            {near.map((n, k) => (
              <li key={k}>
                <b>{t.fixedIn(lang === 'hi' ? n.place_hi || n.place_name : n.place_name, span(t, n.hours_to_fix))}</b>
                {n.note && (
                  <span className="small muted block">
                    {t.officerNote}: {n.note}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
