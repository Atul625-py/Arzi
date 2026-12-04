import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { errorText, useT } from '../i18n.js'
import { useApp } from '../state.js'
import { Alert, BackBar, Icon, Spinner } from '../ui.jsx'

// Phone photos are often 4 to 12 MB. Shrinking to 1600 pixels keeps the writing readable and the upload small.
async function shrink(file, max = 1600) {
  try {
    const img = await createImageBitmap(file)
    const scale = Math.min(1, max / Math.max(img.width, img.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(img.width * scale)
    canvas.height = Math.round(img.height * scale)
    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise((res) => canvas.toBlob(res, 'image/jpeg', 0.85))
    return blob ? new File([blob], 'letter.jpg', { type: 'image/jpeg' }) : file
  } catch {
    return file
  }
}

export default function Photo() {
  const { t } = useT()
  const nav = useNavigate()
  const app = useApp()
  const [file, setFile] = useState(null)
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => () => url && URL.revokeObjectURL(url), [url])

  async function choose(e) {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    setErr('')
    const small = await shrink(f)
    setFile(small)
    setUrl(URL.createObjectURL(small))
  }

  async function send() {
    setBusy(true)
    setErr('')
    try {
      const d = await api.draftMedia(file, 'image', app.gps)
      app.setLastText(d.text_masked)
      app.setDraft(d)
      nav('/check')
    } catch (e) {
      setErr(errorText(e, t))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="screen">
      <BackBar title={t.photoTitle} to="/" />
      {!file && (
        <>
          <div className="photo-tip">
            <Icon name="camera" size={34} color="var(--current-d)" />
            <p>{t.photoTip}</p>
          </div>
          <label className="btn primary file">
            <Icon name="camera" size={20} />
            {t.takePhoto}
            <input type="file" accept="image/*" capture="environment" onChange={choose} />
          </label>
          <label className="btn outline file">
            {t.gallery}
            <input type="file" accept="image/*" onChange={choose} />
          </label>
        </>
      )}
      {file && (
        <>
          <img className="letter" src={url} alt={t.photoTitle} />
          {busy && <Spinner label={t.reading} />}
          {err && (
            <Alert>
              {err}
              {err === t.aiDown && (
                <button className="textbtn" onClick={() => nav('/type')}>
                  {t.typeInstead}
                </button>
              )}
            </Alert>
          )}
          <div className="grow" />
          <div className="bottom">
            <button className="btn primary" onClick={send} disabled={busy}>
              {busy ? t.reading : t.readIt}
            </button>
            <label className="btn outline file">
              {t.anotherPhoto}
              <input type="file" accept="image/*" capture="environment" onChange={choose} />
            </label>
          </div>
        </>
      )}
    </div>
  )
}
