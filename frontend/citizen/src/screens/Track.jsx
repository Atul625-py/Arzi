import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api.js'
import { errorText, useT } from '../i18n.js'
import { STATUS_TONE, statusOf, store, when } from '../state.js'
import { Alert, BackBar, Chip, Icon, Spinner } from '../ui.jsx'
import Relief from './Relief.jsx'

const DOT = {
  filed: 'ok',
  routed: 'ok',
  linked: 'cy',
  review: 'sa',
  emergency: 'al',
  reopened: 'sa',
  assigned: 'bl',
  in_progress: 'bl',
  resolved: 'ok',
  open: 'sa',
}

export default function Track() {
  const { t, lang } = useT()
  const nav = useNavigate()
  const { ticket } = useParams()
  const { search } = useLocation()
  const key = new URLSearchParams(search).get('k') || store.keyFor(ticket)
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [code, setCode] = useState('')
  const [comment, setComment] = useState('')
  const [askNo, setAskNo] = useState(false)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    if (!key) return
    api
      .track(ticket, key)
      .then((x) => {
        setD(x)
        setErr('')
      })
      .catch((e) => setErr(errorText(e, t)))
  }, [ticket, key, t])

  useEffect(() => {
    load()
    const id = setInterval(() => !document.hidden && load(), 20000)
    return () => clearInterval(id)
  }, [load])

  async function answer(resolved) {
    setBusy(true)
    try {
      await api.feedback(ticket, key, resolved, resolved ? null : comment)
      setAskNo(false)
      load()
    } catch (e) {
      setErr(errorText(e, t))
    } finally {
      setBusy(false)
    }
  }

  if (!key) {
    return (
      <div className="screen">
        <BackBar title={t.trackTitle} to="/" />
        <p className="ticket">{ticket}</p>
        <label className="field">
          {t.codeLabel}
          <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} maxLength={6} autoCapitalize="characters" />
        </label>
        <button className="btn primary" disabled={code.trim().length !== 6} onClick={() => nav(`/t/${ticket}?k=${code.trim()}`, { replace: true })}>
          {t.show}
        </button>
      </div>
    )
  }

  const st = statusOf(d)
  const first = d?.items?.[0]
  return (
    <div className="screen">
      <BackBar title={t.trackTitle} to="/" />
      {err && <Alert>{err}</Alert>}
      {!d && !err && <Spinner label="" />}
      {d && (
        <>
          <div className="card head">
            <div className="grow">
              <b>{first ? (lang === 'hi' ? first.problem_hi : first.problem_en) : ticket}</b>
              <span className="mono small muted">{d.ticket_no}</span>
            </div>
            {st && <Chip tone={STATUS_TONE[st]}>{t[`st_${st}`]}</Chip>}
          </div>

          {!d.resolved && d.items.map((it) => <Relief key={`r${it.idx}`} relief={it.relief} showUpdate={false} />)}

          <ol className="timeline">
            {d.events.map((e, k) => (
              <li key={k} className={`tl t-${DOT[e.kind] || 'gy'}`}>
                <span className="tl-dot" />
                <div>
                  <b>{lang === 'hi' ? e.hi : e.en}</b>
                  <span className="small muted">{when(e.at, t, lang)}</span>
                </div>
              </li>
            ))}
          </ol>

          {d.resolved && !d.feedback && (
            <div className="card ask">
              <b>{t.fixedQ}</b>
              {!askNo ? (
                <div className="two-btn">
                  <button className="btn ok" onClick={() => answer(true)} disabled={busy}>
                    {t.fixedYes}
                  </button>
                  <button className="btn outline" onClick={() => setAskNo(true)} disabled={busy}>
                    {t.fixedNo}
                  </button>
                </div>
              ) : (
                <>
                  <textarea value={comment} onChange={(e) => setComment(e.target.value)} placeholder={t.whatsWrong} aria-label={t.whatsWrong} maxLength={500} />
                  <button className="btn primary" onClick={() => answer(false)} disabled={busy}>
                    {t.send}
                  </button>
                </>
              )}
            </div>
          )}
          {d.feedback && (
            <p className={`small ${d.feedback.resolved ? 'ok-text' : 'saffron'}`}>
              {d.feedback.resolved ? t.saidFixed : t.saidNotFixed}
            </p>
          )}

          {d.messages.length > 0 && (
            <section>
              <h2 className="sec">{t.messages}</h2>
              {d.messages.map((m, k) => (
                <p key={k} className="sms">
                  {m.text}
                  <span className="small muted block">{when(m.at, t, lang)}</span>
                </p>
              ))}
            </section>
          )}

          <div className="grow" />
          <p className="small muted center">{t.trackFooter}</p>
          <div className="bottom static">
            <Link className="btn outline" to="/">
              <Icon name="type" size={18} /> {t.newComplaint}
            </Link>
          </div>
        </>
      )}
    </div>
  )
}
