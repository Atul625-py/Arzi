import { useRef, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { errorText, useT } from '../i18n.js'
import { useApp } from '../state.js'
import { Alert, BackBar, CallButtons, CATEGORY_ICON, Chip, Icon, PlacePicker, requestGps } from '../ui.jsx'

const PREVIEW_MIN_CHARS = 12 // fewer calls while typing (v0.5)
const PREVIEW_PAUSE_MS = 800

export default function TypeScreen() {
  const { t, lang } = useT()
  const nav = useNavigate()
  const app = useApp()
  const [text, setText] = useState(app.lastText || '')
  const [preview, setPreview] = useState(null)
  const [picker, setPicker] = useState(false)
  const [gpsState, setGpsState] = useState(app.gps ? 'ok' : 'idle') // idle | working | ok | error
  const [gpsError, setGpsError] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  // A place picked from the list is added to the complaint in words, so the backend reads it like any other.
  const place = app.chosenPlace
  const full = useMemo(() => (place ? `${text.trim()}\nजगह: ${place.name_hi}` : text.trim()), [text, place])

  // "Understanding as you type": keyword rules only, nothing saved. To keep server calls few (v0.5): only after a
  // pause of 0.8 seconds, only from 12 characters, the same text is never asked twice, and an answer that arrives
  // after the text has changed again is ignored.
  const previewCache = useRef(new Map())
  const latestAsked = useRef('')
  useEffect(() => {
    if (text.trim().length < PREVIEW_MIN_CHARS) {
      setPreview(null)
      return undefined
    }
    const key = `${full}|${app.gps ? `${app.gps.lat},${app.gps.lon}` : ''}`
    if (previewCache.current.has(key)) {
      setPreview(previewCache.current.get(key))
      return undefined
    }
    const id = setTimeout(() => {
      latestAsked.current = key
      api
        .preview(full, app.gps)
        .then((p) => {
          if (previewCache.current.size > 50) previewCache.current.clear()
          previewCache.current.set(key, p)
          if (latestAsked.current === key) setPreview(p)
        })
        .catch(() => {})
    }, PREVIEW_PAUSE_MS)
    return () => clearTimeout(id)
  }, [full, app.gps, text])

  const issues = (preview?.issues || []).filter((i) => i.problem_hi)
  const seenPlace = (preview?.issues || []).map((i) => i.place).find(Boolean)
  const duration = (preview?.issues || []).map((i) => i.duration_days).find((d) => d)
  const vulnerable = [...new Set((preview?.issues || []).flatMap((i) => (lang === 'hi' ? i.vulnerable_hi : i.vulnerable)))]

  async function useGps() {
    setGpsState('working')
    setGpsError('')
    try {
      app.setGps(await requestGps(t))
      setGpsState('ok')
    } catch (e) {
      setGpsState('error')
      setGpsError(e.message)
    }
  }

  async function submit() {
    setBusy(true)
    setErr('')
    try {
      const d = await api.draftText(full, app.gps)
      app.setLastText(text)
      app.setDraft(d)
      nav('/check')
    } catch (e) {
      setErr(errorText(e, t))
    } finally {
      setBusy(false)
    }
  }

  const placeLabel = (p) => (lang === 'hi' ? p.name_hi : p.name)
  const tooShort = text.trim().length < 8

  return (
    <div className="screen">
      <BackBar title={t.typeTitle} to="/" />
      <textarea
        className="big-input"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={t.typePlaceholder}
        aria-label={t.typeTitle}
        autoFocus
        maxLength={2000}
      />

      {preview?.emergency && (
        <div className="em-card">
          <div className="em-head">
            <Icon name="alert" size={22} />
            <b>{t.emTitle}</b>
          </div>
          <CallButtons contacts={preview.emergency.contacts} />
        </div>
      )}

      {(issues.length > 0 || seenPlace || duration || vulnerable.length > 0) && (
        <section aria-live="polite">
          <h2 className="sec cy">
            <Icon name="spark" size={14} /> {t.recognised}
          </h2>
          <div className="chips">
            {issues.map((i, k) => (
              <Chip key={k} icon={CATEGORY_ICON[i.category] || 'spark'}>
                {lang === 'hi' ? i.problem_hi : i.problem_en}
              </Chip>
            ))}
            {seenPlace && !place && <Chip icon="pin">{placeLabel(seenPlace)}</Chip>}
            {duration ? <Chip icon="clock">{t.days(duration)}</Chip> : null}
            {vulnerable.length > 0 && (
              <Chip icon="users" tone="sa">
                {vulnerable.join(', ')}
              </Chip>
            )}
          </div>
          <p className="note">{t.recognisedNote}</p>
        </section>
      )}

      <section>
        <h2 className="sec">{t.placeTitle}</h2>
        <div className="card place">
          <Icon name="pin" size={22} />
          <div className="grow">
            {place ? (
              <>
                <b>{placeLabel(place)}</b>
                <span className="small muted">{t.placeChosen}</span>
              </>
            ) : seenPlace && seenPlace.score >= 0.75 ? (
              <>
                <b>{placeLabel(seenPlace)}</b>
                <span className="small muted">{app.gps ? t.gpsAbout(app.gps.acc) : t.placeFromText}</span>
              </>
            ) : seenPlace ? (
              <>
                <b>{placeLabel(seenPlace)}</b>
                <span className="small saffron">{t.placeVague}</span>
              </>
            ) : (
              <>
                <b className="muted">{t.placeNone}</b>
                {app.gps && <span className="small muted">{t.gpsAbout(app.gps.acc)}</span>}
              </>
            )}
          </div>
          <button className="pill" onClick={() => setPicker(true)}>
            {place || seenPlace ? t.change : t.pickFromList}
          </button>
        </div>
        {!app.gps && (
          <button className="textbtn" onClick={useGps} disabled={gpsState === 'working'}>
            <Icon name="locate" size={18} />
            {gpsState === 'working' ? t.gpsWorking : t.useGps}
          </button>
        )}
        {gpsState === 'error' && <p className="small saffron">{gpsError}</p>}
      </section>

      {err && <Alert>{err}</Alert>}
      <div className="grow" />
      <div className="bottom">
        <button className="btn primary" onClick={submit} disabled={busy || tooShort}>
          {busy ? t.sending : tooShort && text.trim() ? t.tooShort : t.continue}
        </button>
      </div>

      {picker && (
        <PlacePicker
          onClose={() => setPicker(false)}
          onPick={(p) => {
            app.setChosenPlace(p)
            setPicker(false)
          }}
        />
      )}
    </div>
  )
}
