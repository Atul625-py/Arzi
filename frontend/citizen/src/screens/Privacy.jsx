import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { useT } from '../i18n.js'
import { store } from '../state.js'
import { BackBar, Icon } from '../ui.jsx'

// What is collected and why, in plain words, shown before anything is sent.
export default function Privacy() {
  const { t } = useT()
  const nav = useNavigate()
  const next = useLocation().state?.next
  const [services, setServices] = useState([])
  const [days, setDays] = useState(30)    // the server's setting (ARZI_CONTACT_RETENTION_DAYS); 30 by default
  useEffect(() => {
    api
      .health()
      .then((h) => {
        if (h?.privacy?.contact_retention_days) setDays(h.privacy.contact_retention_days)
        setServices(h?.privacy?.outside_ai_services || []) // named in the notice: who receives voice and photos
      })
      .catch(() => {})
  }, [])
  return (
    <div className="screen">
      <BackBar title={t.privacyTitle} to="/" />
      <ul className="privacy">
        {t.privacyItems(days, services).map((line, k) => (
          <li key={k}>
            <Icon name={['type', 'spark', 'pin', 'lock', 'lock', 'users', 'alert'][k] || 'check'} size={20} color="var(--current-d)" />
            <span>{line}</span>
          </li>
        ))}
      </ul>
      <div className="grow" />
      <div className="bottom">
        <button
          className="btn primary"
          onClick={() => {
            store.setConsent()
            nav(next || '/', { replace: true })
          }}
        >
          {t.agree}
        </button>
      </div>
    </div>
  )
}
