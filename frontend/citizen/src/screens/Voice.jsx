import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { errorText, useT } from '../i18n.js'
import { useApp } from '../state.js'
import { BackBar, Icon, Spinner } from '../ui.jsx'
import { toWav16k } from '../wav.js'

const MAX_SECONDS = 120
const BARS = 28

// Records a voice note in the browser, then sends it once. The words appear on the next screen: the
// transcription happens on the server after recording stops, so nothing on this screen pretends to be live text.
export default function Voice() {
  const { t } = useT()
  const nav = useNavigate()
  const app = useApp()
  const [state, setState] = useState('asking') // asking | recording | sending | error
  const [err, setErr] = useState('')
  const [seconds, setSeconds] = useState(0)
  const [levels, setLevels] = useState(() => Array(BARS).fill(0))
  const r = useRef({})
  // The latest app state and words, read by the recorder callbacks without restarting the recording.
  const latest = useRef({})
  latest.current = { app, nav, t }

  const cleanup = useCallback(() => {
    const x = r.current
    if (x.timer) clearInterval(x.timer)
    if (x.raf) cancelAnimationFrame(x.raf)
    if (x.rec) {
      x.rec.ondataavailable = null
      x.rec.onstop = null
      if (x.rec.state !== 'inactive') x.rec.stop()
    }
    x.stream?.getTracks().forEach((tr) => tr.stop())
    x.ctx?.close().catch(() => {})
    r.current = {}
  }, [])

  const send = useCallback(
    async (chunks, type) => {
      const { app, nav, t } = latest.current
      cleanup()
      if (!chunks.length) {
        setErr(t.micDenied)
        setState('error')
        return
      }
      const ext = type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm'
      const recorded = new File(chunks, `voice-note.${ext}`, { type: type || 'audio/webm' })
      setState('sending')
      const wav = await toWav16k(recorded) // 16 kHz mono WAV: what Gnani and Gemini both read
      const file = wav ? new File([wav], 'voice-note.wav', { type: 'audio/wav' }) : recorded
      try {
        const d = await api.draftMedia(file, 'audio', app.gps)
        app.setLastText(d.text_masked)
        app.setDraft(d)
        nav('/check', { replace: true })
      } catch (e) {
        setErr(errorText(e, t))
        setState('error')
      }
    },
    [cleanup],
  )

  const start = useCallback(async () => {
    const { t } = latest.current
    setErr('')
    setSeconds(0)
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setErr(t.noMic)
      setState('error')
      return
    }
    setState('asking')
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      setErr(t.micDenied)
      setState('error')
      return
    }
    const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg'].find((m) => MediaRecorder.isTypeSupported?.(m))
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
    const chunks = []
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    rec.onstop = () => send(chunks, rec.mimeType || mime || '')
    rec.start(250)

    // Real loudness bars from the microphone, so the citizen can see that they are being heard.
    const ctx = new (window.AudioContext || window.webkitAudioContext)()
    const analyser = ctx.createAnalyser()
    analyser.fftSize = 1024
    ctx.createMediaStreamSource(stream).connect(analyser)
    const data = new Uint8Array(analyser.fftSize)
    let last = 0
    const draw = (now) => {
      if (now - last > 70) {
        last = now
        analyser.getByteTimeDomainData(data)
        let sum = 0
        for (let i = 0; i < data.length; i += 1) sum += ((data[i] - 128) / 128) ** 2
        const level = Math.min(1, Math.sqrt(sum / data.length) * 4)   // loudness of the last moment
        setLevels((l) => [...l.slice(1), level])
      }
      r.current.raf = requestAnimationFrame(draw)
    }
    const timer = setInterval(() => {
      setSeconds((s) => {
        if (s + 1 >= MAX_SECONDS && rec.state === 'recording') rec.stop()
        return s + 1
      })
    }, 1000)
    r.current = { stream, rec, ctx, timer, raf: requestAnimationFrame(draw) }
    setState('recording')
  }, [send])

  useEffect(() => {
    start()
    return cleanup
  }, [start, cleanup])

  const stop = () => {
    const rec = r.current.rec
    if (rec && rec.state === 'recording') rec.stop()
  }

  const mm = String(Math.floor(seconds / 60))
  const ss = String(seconds % 60).padStart(2, '0')

  return (
    <div className="screen dark">
      <BackBar title={t.voiceTitle} to="/" dark />
      {state === 'recording' && (
        <>
          <div className="rec-meta">
            <span className="dot" />
            <span className="mono">
              {mm}:{ss}
            </span>
          </div>
          <div className="wave" aria-hidden="true">
            {levels.map((v, i) => (
              <i key={i} style={{ height: `${8 + v * 92}%` }} />
            ))}
          </div>
          <p className="hint">{t.voiceHint}</p>
          <div className="grow" />
          <button className="stop" onClick={stop} aria-label={t.stop}>
            <span />
          </button>
          <p className="stop-label">{t.stop}</p>
        </>
      )}
      {state === 'asking' && <Spinner label={t.askingMic} />}
      {state === 'sending' && <Spinner label={t.understanding} />}
      {state === 'error' && (
        <div className="dark-error">
          <Icon name="alert" size={28} />
          <p>{err}</p>
          <button className="btn primary" onClick={() => nav('/type', { replace: true })}>
            {t.typeInstead}
          </button>
          {err !== t.noMic && (
            <button className="btn ghost-dark" onClick={start}>
              {t.tryAgain}
            </button>
          )}
        </div>
      )}
    </div>
  )
}
