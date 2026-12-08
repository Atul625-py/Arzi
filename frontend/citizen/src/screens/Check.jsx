import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { errorText, useT } from '../i18n.js'
import { cleanPhone, MOBILE, store, useApp } from '../state.js'
import { Alert, BackBar, CallButtons, Icon, Masked, PlacePicker, Spinner } from '../ui.jsx'

function remember(ack) {
  const first = ack.items[0] || {}
  store.addMine({
    ticket: ack.ticket_no,
    key: ack.track_key,
    title_hi: [first.problem_hi, first.place].filter(Boolean).join(', '),
    title_en: [first.problem_en, first.place].filter(Boolean).join(', '),
    at: new Date().toISOString(),
  })
}

// Read aloud with the phone's own voice. Returns false when the phone has no voice for the language.
function speak(text, lang) {
  if (!('speechSynthesis' in window)) return false
  const u = new SpeechSynthesisUtterance(text)
  u.lang = lang === 'hi' ? 'hi-IN' : 'en-IN'
  const voice = window.speechSynthesis.getVoices().find((v) => (v.lang || '').toLowerCase().startsWith(lang === 'hi' ? 'hi' : 'en'))
  if (voice) u.voice = voice
  window.speechSynthesis.cancel()
  window.speechSynthesis.speak(u)
  return Boolean(voice) || lang !== 'hi'
}

function englishReadback(items) {
  const said = items.map((i) => `${i.problem_en}${i.place_en ? ` in ${i.place_en}` : ''}${i.duration_days ? `, for ${i.duration_days} days` : ''}`)
  const offices = items.map((i) => i.office_en).filter(Boolean)
  const where = offices.length === items.length ? `It will go to ${offices.join(' and ')}.` : 'An officer will send it to the right office.'
  return `We understood: ${said.join('; ')}. ${where} Is this right?`
}

export default function Check() {
  const app = useApp()
  const d = app.draft
  if (!d) return <Navigate to="/" replace />
  if (d.lane === 'emergency' && d.ticket_no) return <EmergencyFiled d={d} />
  return <ReadBack d={d} />
}

function PhoneBox({ value, onChange, error }) {
  const { t } = useT()
  return (
    <div className="phonebox">
      <label htmlFor="phone">{t.phoneLabel}</label>
      <input
        id="phone"
        type="tel"
        inputMode="tel"
        autoComplete="tel"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={t.phonePlaceholder}
        maxLength={16}
      />
      {error && <p className="small alarm">{error}</p>}
      <p className="small muted">
        <Icon name="lock" size={13} /> {t.phoneNote}
      </p>
    </div>
  )
}

// Arzi asks only when the answer changes what happens to the complaint (the office, how urgent it is, or whether
// it is an emergency). Buttons, not typing; always skippable.
function QuestionCard({ q, busy, onAnswer }) {
  const { t, lang } = useT()
  const danger = q.id === 'danger_now'
  return (
    <div className={`card ask qcard ${danger ? 'danger' : ''}`} role="group" aria-label={lang === 'hi' ? q.text_hi : q.text_en}>
      <b className="qtitle">
        {danger && <Icon name="alert" size={18} />} {lang === 'hi' ? q.text_hi : q.text_en}
      </b>
      <div className="qopts">
        {q.options.map((o) => (
          <button key={o.id} className={`btn ${danger && o.id === 'yes' ? 'alarm-btn' : 'outline'} qopt`} disabled={busy} onClick={() => onAnswer(o.id)}>
            {lang === 'hi' ? o.hi : o.en}
          </button>
        ))}
      </div>
      <p className="small muted qwhy">
        <b>{t.whyAsk}</b> {lang === 'hi' ? q.why_hi : q.why_en}
      </p>
      {q.skippable && (
        <button className="textbtn" disabled={busy} onClick={() => onAnswer('skip')}>
          {t.skipThis}
        </button>
      )}
    </div>
  )
}

function ReadBack({ d }) {
  const { t, lang } = useT()
  const nav = useNavigate()
  const app = useApp()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [phone, setPhone] = useState('')
  const [phoneErr, setPhoneErr] = useState('')
  const [answer, setAnswer] = useState('')
  const [picker, setPicker] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [noVoice, setNoVoice] = useState(false)
  const items = d.readback.items
  const kinds = d.input_kinds || []
  const askedFor = d.followup && !d.ticket_no ? d.followup : null

  useEffect(() => () => window.speechSynthesis?.cancel(), [])

  function listen() {
    if (speaking) {
      window.speechSynthesis.cancel()
      setSpeaking(false)
      return
    }
    const ok = speak(lang === 'hi' ? d.readback.speak_hi : englishReadback(items), lang)
    setNoVoice(!ok)
    setSpeaking(true)
    const poll = setInterval(() => {
      if (!window.speechSynthesis.speaking) {
        setSpeaking(false)
        clearInterval(poll)
      }
    }, 400)
  }

  async function sendAnswer(text) {
    const a = (text ?? answer).trim()
    if (!a) return
    setBusy(true)
    setErr('')
    try {
      app.setDraft(await api.answer(d.draft_id, d.followup.field, a))
      setAnswer('')
    } catch (e) {
      setErr(errorText(e, t))
    } finally {
      setBusy(false)
    }
  }

  async function sendChoice(id) {
    setBusy(true)
    setErr('')
    try {
      const next = await api.question(d.draft_id, d.question.id, id)
      app.setDraft(next)
    } catch (e) {
      setErr(errorText(e, t))
    } finally {
      setBusy(false)
    }
  }

  async function file(insist = false) {
    const p = cleanPhone(phone)
    if (p && !MOBILE.test(p)) {
      setPhoneErr(t.phoneBad)
      return
    }
    setPhoneErr('')
    setBusy(true)
    setErr('')
    try {
      const ack = await api.confirm(d.draft_id, { insist, phone: p || null })
      remember(ack)
      app.setAck(ack)
      nav('/done', { replace: true })
    } catch (e) {
      setErr(errorText(e, t))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="screen">
      <BackBar title={t.checkTitle} />
      <h1 className="h1 small-h">{t.understood}</h1>

      {kinds.some((k) => k === 'voice' || k === 'photo') && (
        <details className="said" open>
          <summary>{kinds.includes('voice') ? t.heard : t.readText}</summary>
          <Masked text={d.text_masked} />
          {d.pii?.length > 0 && <p className="small muted">{t.maskedNote}</p>}
        </details>
      )}

      {d.question && !d.ticket_no && <QuestionCard q={d.question} busy={busy} onAnswer={sendChoice} />}

      {items.length > 1 && <p className="note-strong">{t.nProblems(items.length)}</p>}
      {items.map((it, k) => (
        <div className="card rb" key={k}>
          <div className="rb-row">
            <span>{t.rowProblem}</span>
            <b>{lang === 'hi' ? it.problem_hi : it.problem_en}</b>
          </div>
          <div className="rb-row">
            <span>{t.rowPlace}</span>
            <b className={it.place_en ? '' : 'saffron'}>{(lang === 'hi' ? it.place_hi : it.place_en) || t.unknownPlace}</b>
          </div>
          <div className="rb-row">
            <span>{t.rowSince}</span>
            <b>{it.duration_days ? t.days(it.duration_days) : '–'}</b>
          </div>
          <div className="rb-row">
            <span>{t.rowSpecial}</span>
            <b>{(lang === 'hi' ? it.vulnerable_hi : it.vulnerable).join(', ') || '–'}</b>
          </div>
          <div className="rb-row">
            <span>{t.rowOffice}</span>
            <b>{(lang === 'hi' ? it.office_hi : it.office_en) || (lang === 'hi' ? it.office_note_hi : it.office_note_en)}</b>
          </div>
        </div>
      ))}

      {(d.asked || []).filter((a) => a.answer !== 'skip').length > 0 && (
        <div className="card told">
          <b>{t.youTold}</b>
          {d.asked.filter((a) => a.answer !== 'skip').map((a) => (
            <div key={a.id} className="told-row">
              <span>{lang === 'hi' ? a.text_hi : a.text_en}</span>
              <b>{lang === 'hi' ? a.answer_hi : a.answer_en}</b>
              {(lang === 'hi' ? a.why_hi : a.why_en) && <p className="small muted">{lang === 'hi' ? a.why_hi : a.why_en}</p>}
            </div>
          ))}
        </div>
      )}

      <button className="listen" onClick={listen}>
        <Icon name="speaker" size={20} />
        {speaking ? t.stopListen : t.listen}
      </button>
      {noVoice && <p className="small muted">{t.noVoice}</p>}

      {askedFor && (
        <div className="card ask">
          <b>{t.question}</b>
          <p>{lang === 'hi' ? askedFor.hi : askedFor.en}</p>
          <div className="ask-row">
            <input value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder={lang === 'hi' ? 'जैसे: जानकीपुरम' : 'For example: Jankipuram'} aria-label={t.answer} />
            <button className="btn primary small-btn" onClick={() => sendAnswer()} disabled={busy || !answer.trim()}>
              {t.answer}
            </button>
          </div>
          {askedFor.field === 'place' && (
            <button className="textbtn" onClick={() => setPicker(true)}>
              <Icon name="pin" size={16} /> {t.pickFromList}
            </button>
          )}
        </div>
      )}

      {d.redirect && (
        <div className="card redirect">
          <b>{t.redirectTitle}</b>
          <p>{t.redirectGo(lang === 'hi' ? d.redirect.channel_hi : d.redirect.channel_en)}</p>
        </div>
      )}

      <PhoneBox value={phone} onChange={setPhone} error={phoneErr} />
      {err && <Alert>{err}</Alert>}
      {busy && <Spinner label={t.filing} />}

      <div className="bottom">
        {d.redirect ? (
          <>
            <button className="btn outline" onClick={() => file(true)} disabled={busy}>
              {t.fileAnyway}
            </button>
            <Link className="btn primary" to="/">
              {t.goHome}
            </Link>
          </>
        ) : (
          <>
            <button className="btn primary" onClick={() => file(false)} disabled={busy}>
              {t.yes}
            </button>
            {askedFor && (
              <button className="textbtn center" onClick={() => file(false)} disabled={busy}>
                {t.skipQuestion}
              </button>
            )}
            <button className="btn outline" onClick={() => nav('/type')} disabled={busy}>
              {t.edit}
            </button>
          </>
        )}
      </div>

      {picker && (
        <PlacePicker
          onClose={() => setPicker(false)}
          onPick={(p) => {
            setPicker(false)
            sendAnswer(p.name_hi)
          }}
        />
      )}
    </div>
  )
}

// An emergency is filed the moment it is recognised; this screen puts the helplines first.
function EmergencyFiled({ d }) {
  const { t, lang } = useT()
  const app = useApp()
  const [ack, setAck] = useState(null)
  const [phone, setPhone] = useState('')
  const [phoneErr, setPhoneErr] = useState('')
  const [saved, setSaved] = useState(false)
  const [err, setErr] = useState('')
  const loaded = useRef(false)

  useEffect(() => {
    if (loaded.current) return
    loaded.current = true
    api
      .confirm(d.draft_id, {})
      .then((a) => {
        remember(a)
        app.setAck(a)
        setAck(a)
        setSaved(a.has_phone)
      })
      .catch((e) => setErr(errorText(e, t)))
  }, [app, d.draft_id, t])

  async function savePhone() {
    const p = cleanPhone(phone)
    if (!MOBILE.test(p)) {
      setPhoneErr(t.phoneBad)
      return
    }
    setPhoneErr('')
    try {
      const a = await api.confirm(d.draft_id, { phone: p })
      setAck(a)
      setSaved(a.has_phone)
    } catch (e) {
      setErr(errorText(e, t))
    }
  }

  const em = d.emergency
  return (
    <div className="screen">
      <BackBar title={t.emTitle} to="/" />
      <div className="em-card big">
        <div className="em-head">
          <Icon name="alert" size={26} />
          <b>{lang === 'hi' ? em.message_hi : em.message_en}</b>
        </div>
        <CallButtons contacts={em.contacts} />
      </div>
      <p className="em-filed">{t.emFiled(d.ticket_no)}</p>
      {!saved ? (
        <>
          <PhoneBox value={phone} onChange={setPhone} error={phoneErr} />
          <button className="btn outline" onClick={savePhone} disabled={!phone.trim()}>
            {t.savePhone}
          </button>
        </>
      ) : (
        <p className="small ok-text">
          <Icon name="check" size={15} /> {t.phoneSaved}
        </p>
      )}
      {err && <Alert>{err}</Alert>}
      <div className="grow" />
      {ack && (
        <div className="bottom">
          <Link className="btn primary" to={`/t/${ack.ticket_no}?k=${ack.track_key}`}>
            {t.seeStatus}
          </Link>
        </div>
      )}
    </div>
  )
}
