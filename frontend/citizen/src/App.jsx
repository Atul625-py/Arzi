import { useCallback, useEffect, useMemo, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { LangCtx } from './i18n.js'
import { AppCtx, store } from './state.js'
import Check from './screens/Check.jsx'
import Done from './screens/Done.jsx'
import Home from './screens/Home.jsx'
import Lookup from './screens/Lookup.jsx'
import Photo from './screens/Photo.jsx'
import Privacy from './screens/Privacy.jsx'
import Track from './screens/Track.jsx'
import TypeScreen from './screens/Type.jsx'
import Voice from './screens/Voice.jsx'

export default function App() {
  const [lang, setLangState] = useState(store.lang())
  const setLang = useCallback((l) => {
    store.setLang(l)
    setLangState(l)
  }, [])
  useEffect(() => {
    document.documentElement.lang = lang
  }, [lang])

  // One complaint in progress. Nothing here is saved on the phone except tickets and their codes.
  const [draft, setDraft] = useState(null)
  const [ack, setAck] = useState(null)
  const [gps, setGps] = useState(null)
  const [chosenPlace, setChosenPlace] = useState(null)
  const [lastText, setLastText] = useState('')
  const reset = useCallback(() => {
    setDraft(null)
    setAck(null)
    setChosenPlace(null)
    setLastText('')
  }, [])
  const app = useMemo(
    () => ({ draft, setDraft, ack, setAck, gps, setGps, chosenPlace, setChosenPlace, lastText, setLastText, reset }),
    [draft, ack, gps, chosenPlace, lastText, reset],
  )

  return (
    <LangCtx.Provider value={{ lang, setLang }}>
      <AppCtx.Provider value={app}>
        <div className="phone">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/type" element={<TypeScreen />} />
            <Route path="/voice" element={<Voice />} />
            <Route path="/photo" element={<Photo />} />
            <Route path="/check" element={<Check />} />
            <Route path="/done" element={<Done />} />
            <Route path="/t/:ticket" element={<Track />} />
            <Route path="/track" element={<Lookup />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </AppCtx.Provider>
    </LangCtx.Provider>
  )
}
