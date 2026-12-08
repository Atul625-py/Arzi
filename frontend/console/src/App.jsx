import { useCallback, useState } from 'react'
import { Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api, getOfficer, saveOfficer } from './api.js'
import { DataCtx } from './data.js'
import { usePoll } from './hooks.js'
import { Icon, LogoMark } from './icons.jsx'
import { ToastProvider } from './ui.jsx'
import Audit from './pages/Audit.jsx'
import Demo from './pages/Demo.jsx'
import Incidents from './pages/Incidents.jsx'
import Issue from './pages/Issue.jsx'
import MapPage from './pages/MapPage.jsx'
import Queue from './pages/Queue.jsx'
import Review from './pages/Review.jsx'

const CRUMBS = { '/': 'Priority queue', '/map': 'Hotspot map', '/review': 'Human review', '/incidents': 'Connected problems', '/audit': 'Audit log', '/demo': 'Demo tools' }

function initials(name) {
  return (name || '?')
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0])
    .join('')
    .toUpperCase()
}

export default function App() {
  const queue = usePoll(api.queue, [], 5000)
  const review = usePoll(api.review, [], 5000)
  const health = usePoll(api.health, [], 15000)
  const cats = usePoll(api.categories, [], 0)
  const offices = usePoll(api.offices, [], 0)
  const [officer, setOfficer] = useState(getOfficer())
  const { reload: rq } = queue
  const { reload: rr } = review
  const { reload: rh } = health
  const refreshAll = useCallback(() => {
    rq()
    rr()
    rh()
  }, [rq, rr, rh])
  const updateOfficer = useCallback((o) => {
    saveOfficer(o)
    setOfficer(o)
  }, [])
  const value = { queue, review, health, cats: cats.data || [], offices: offices.data || [], refreshAll, officer }

  return (
    <ToastProvider>
      <DataCtx.Provider value={value}>
        <div className="shell">
          <Sidebar reviewCount={review.data?.length || 0} incidentCount={queue.data?.incidents_suggested || 0} officer={officer} />
          <div className="main">
            <TopBar health={health.data} officer={officer} onOfficer={updateOfficer} />
            <main className="page">
              <Routes>
                <Route path="/" element={<Queue />} />
                <Route path="/issues/:id" element={<Issue />} />
                <Route path="/map" element={<MapPage />} />
                <Route path="/review" element={<Review />} />
                <Route path="/incidents" element={<Incidents />} />
                <Route path="/audit" element={<Audit />} />
                <Route path="/demo" element={<Demo />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </main>
          </div>
        </div>
      </DataCtx.Provider>
    </ToastProvider>
  )
}

function Sidebar({ reviewCount, incidentCount, officer }) {
  const { pathname } = useLocation()
  const on = ({ isActive }) => (isActive ? 'active' : '')
  return (
    <aside className="side">
      <div className="brand">
        <LogoMark size={30} />
        <span>arzi</span>
        <small>अर्ज़ी</small>
      </div>
      <nav className="nav">
        <NavLink to="/" className={() => (pathname === '/' || pathname.startsWith('/issues') ? 'active' : '')}>
          <Icon name="inbox" />
          Priority queue
        </NavLink>
        <NavLink to="/map" className={on}>
          <Icon name="map" />
          Hotspot map
        </NavLink>
        <NavLink to="/review" className={on}>
          <Icon name="scale" />
          Human review
          {reviewCount > 0 && <span className="badge">{reviewCount}</span>}
        </NavLink>
        <NavLink to="/incidents" className={on}>
          <Icon name="layers" />
          Connected problems
          {incidentCount > 0 && <span className="badge">{incidentCount}</span>}
        </NavLink>
        <NavLink to="/audit" className={on}>
          <Icon name="shield" />
          Audit log
        </NavLink>
        <div className="sep" />
        <NavLink to="/demo" className={on}>
          <Icon name="play" />
          Demo tools
        </NavLink>
      </nav>
      <div className="jur">
        Signed in as<b>{officer.name}</b>District grievance cell, Lucknow
        <span className="syn">All data shown is synthetic</span>
      </div>
    </aside>
  )
}

function TopBar({ health, officer, onOfficer }) {
  const { pathname } = useLocation()
  const crumb = pathname.startsWith('/issues/')
    ? `Issues / ${decodeURIComponent(pathname.split('/')[2] || '')}`
    : CRUMBS[pathname] || ''
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState(officer)
  return (
    <header className="top">
      <div className="crumb">
        Lucknow district / <b>{crumb}</b>
      </div>
      <div className="grow" />
      {health &&
        (health.llm ? (
          <span className="chip c-cy" title={`Embeddings: ${health.embedder}`}>
            <Icon name="spark" size={13} />
            AI: {health.llm_model}
          </span>
        ) : (
          <span className="chip c-sa" title="No OpenAI key is set, so extraction uses the keyword rules and local matching">
            <Icon name="spark" size={13} />
            AI offline: keyword rules
          </span>
        ))}
      <button
        className="av"
        onClick={() => {
          setDraft(officer)
          setOpen((v) => !v)
        }}
        title="Change officer"
        aria-label="Change officer"
      >
        {initials(officer.name)}
      </button>
      {open && (
        <div className="pop">
          <label className="lbl" htmlFor="officer-name">Officer name (recorded in the audit log)</label>
          <input id="officer-name" className="inp" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
          <label className="lbl" htmlFor="officer-token" style={{ marginTop: 10 }}>
            Officer token (only if the API sets one)
          </label>
          <input
            id="officer-token"
            className="inp"
            type="password"
            value={draft.token}
            onChange={(e) => setDraft({ ...draft, token: e.target.value })}
          />
          <div className="row" style={{ marginTop: 12, justifyContent: 'flex-end' }}>
            <button className="btn b-out b-sm" onClick={() => setOpen(false)}>
              Cancel
            </button>
            <button
              className="btn b-pri b-sm"
              onClick={() => {
                onOfficer({ name: draft.name.trim() || 'Nodal officer', token: draft.token.trim() })
                setOpen(false)
              }}
            >
              Save
            </button>
          </div>
        </div>
      )}
    </header>
  )
}
