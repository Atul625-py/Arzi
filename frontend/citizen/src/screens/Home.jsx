import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { useT } from '../i18n.js'
import { STATUS_TONE, statusOf, store, useApp } from '../state.js'
import { Chip, Icon, LangToggle, LogoMark } from '../ui.jsx'

export default function Home() {
  const { t, lang } = useT()
  const nav = useNavigate()
  const app = useApp()
  const [mine] = useState(store.mine())
  const [status, setStatus] = useState({})

  // Fresh status for the most recent complaints saved on this phone.
  useEffect(() => {
    let alive = true
    Promise.all(
      mine.slice(0, 5).map((c) =>
        api
          .track(c.ticket, c.key)
          .then((d) => [c.ticket, statusOf(d)])
          .catch(() => [c.ticket, null]),
      ),
    ).then((rows) => alive && setStatus(Object.fromEntries(rows)))
    return () => {
      alive = false
    }
  }, [mine])

  // The privacy notice comes before anything is sent, once per phone.
  const go = (path) => {
    app.reset()
    if (store.consent()) nav(path)
    else nav('/privacy', { state: { next: path } })
  }

  return (
    <div className="screen home">
      <header className="top">
        <div className="brand">
          <LogoMark />
          <span lang="hi">अर्ज़ी</span>
        </div>
        <LangToggle />
      </header>

      <p className="hello">{t.hello}</p>
      <h1 className="h1">{t.homeTitle}</h1>
      <p className="sub">{t.homeSub}</p>

      <button className="speak" onClick={() => go('/voice')}>
        <span className="mic">
          <Icon name="mic" size={46} color="#251703" sw={1.9} />
        </span>
        <span>
          <b>{t.speak}</b>
          <small>{t.speakSub}</small>
        </span>
      </button>

      <ul className="ways">
        <li>
          <button className="way" onClick={() => go('/type')}>
            <span>
              <b>{t.type}</b>
              <small>{t.typeSub}</small>
            </span>
            <Icon name="chevron" size={18} />
          </button>
        </li>
        <li>
          <button className="way" onClick={() => go('/photo')}>
            <span>
              <b>{t.photo}</b>
              <small>{t.photoSub}</small>
            </span>
            <Icon name="chevron" size={18} />
          </button>
        </li>
        <li>
          <Link className="way" to="/track">
            <span>
              <b>{t.trackOther}</b>
            </span>
            <Icon name="chevron" size={18} />
          </Link>
        </li>
      </ul>

      {mine.length > 0 && (
        <section className="mine">
          <h2 className="sec">{t.mine}</h2>
          {mine.slice(0, 5).map((c) => {
            const st = status[c.ticket]
            return (
              <Link key={c.ticket} className="card row-link" to={`/t/${c.ticket}?k=${c.key}`}>
                <span className="grow">
                  <b>{lang === 'hi' ? c.title_hi : c.title_en}</b>
                  <span className="mono small">{c.ticket}</span>
                </span>
                {st && (
                  <Chip tone={STATUS_TONE[st]} icon={st === 'resolved' ? 'check' : undefined}>
                    {t[`st_${st}`]}
                  </Chip>
                )}
                <Icon name="chevron" size={18} color="var(--muted)" />
              </Link>
            )
          })}
        </section>
      )}

      <div className="grow" />
      <p className="privacy-line">
        <Icon name="lock" size={15} />
        <span>
          {t.privacyLine} <Link to="/privacy">{t.rules}</Link>
        </span>
      </p>
      <p className="demo-note">{t.demoNote}</p>
      <a className="em-strip" href="tel:112">
        <span>{t.emergencyStrip}</span>
        <span className="num">
          <Icon name="phone" size={16} />
          112
        </span>
      </a>
    </div>
  )
}
