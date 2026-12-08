import { useCallback, useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api, getOfficer, getSession, saveOfficer, saveSession } from './api.js'
import { DataCtx } from './data.js'
import { usePoll } from './hooks.js'
import { LogoMark } from './icons.jsx'
import { ToastProvider } from './ui.jsx'
import Alerts from './pages/Alerts.jsx'
import Analytics from './pages/Analytics.jsx'
import Audit from './pages/Audit.jsx'
import Demo from './pages/Demo.jsx'
import Incidents from './pages/Incidents.jsx'
import Issue from './pages/Issue.jsx'
import Login from './pages/Login.jsx'
import MapPage from './pages/MapPage.jsx'
import Queue from './pages/Queue.jsx'
import Review from './pages/Review.jsx'

const CRUMBS = { '/': 'Priority queue', '/map': 'Hotspot map', '/review': 'Human review', '/incidents': 'Connected problems', '/alerts': 'Alerts', '/analytics': 'Analytics', '/audit': 'Audit log', '/demo': 'Demo tools' }

function initials(name) {
  return (name || '?')
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0])
    .join('')
    .toUpperCase()
}

// With officer accounts (v0.5) the console opens on the login; the role and office come from the account.
export default function App() {
  const health = usePoll(api.health, [], 15000)
  const [session, setSession] = useState(getSession())
  const [ended, setEnded] = useState(false)
  useEffect(() => {
    const end = () => {
      setSession((s) => {
        if (s) setEnded(true)
        return null
      })
    }
    window.addEventListener('arzi:session-ended', end)
    return () => window.removeEventListener('arzi:session-ended', end)
  }, [])
  const mode = health.data?.auth?.mode
  if (!health.data && health.loading) return <div className="boot" />
  if (mode === 'accounts' && !session) {
    return (
      <Login
        health={health.data}
        ended={ended}
        onLogin={(acc) => {
          saveSession(acc)
          saveOfficer({ name: acc.name, token: '', desk: acc.role === 'desk' ? acc.office_id : '' })
          setEnded(false)
          setSession(acc)
        }}
      />
    )
  }
  const logout = async () => {
    try {
      await api.logout()
    } catch {
      /* the session may already have ended */
    }
    saveSession(null)
    saveOfficer({ name: 'Nodal officer', token: '', desk: '' })
    setSession(null)
  }
  return <Shell health={health} account={mode === 'accounts' ? session : null} onLogout={logout} />
}

function Shell({ health, account, onLogout }) {
  const queue = usePoll(api.queue, [], 5000)
  const review = usePoll(api.review, [], 5000)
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
  const updateOfficer = useCallback(
    (o) => {
      saveOfficer(o)
      setOfficer(o)
      refreshAll()
    },
    [refreshAll],
  )
  const officeList = offices.data || []
  const deskOffice = officer.desk ? officeList.find((o) => o.office_id === officer.desk) || { office_id: officer.desk, short_en: officer.desk } : null
  const value = { queue, review, health, cats: cats.data || [], offices: officeList, refreshAll, officer, deskOffice, account }

  return (
    <ToastProvider>
      <DataCtx.Provider value={value}>
        <div className="shell">
          <Sidebar
            reviewCount={review.data?.length || 0}
            incidentCount={queue.data?.incidents_suggested || 0}
            alertCount={queue.data?.alerts_count || 0}
            openCount={queue.data?.stats?.open_issues || 0}
            officer={officer}
            deskOffice={deskOffice}
            account={account}
            onLogout={onLogout}
          />
          <div className="main">
            <TopBar health={health.data} officer={officer} onOfficer={updateOfficer} offices={officeList} deskOffice={deskOffice} account={account} onLogout={onLogout} />
            <main className="page">
              <Routes>
                <Route path="/" element={<Queue />} />
                <Route path="/issues/:id" element={<Issue />} />
                <Route path="/map" element={<MapPage />} />
                <Route path="/review" element={<Review />} />
                <Route path="/incidents" element={<Incidents />} />
                <Route path="/alerts" element={<Alerts />} />
                <Route path="/analytics" element={<Analytics />} />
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

function Sidebar({ reviewCount, incidentCount, alertCount, officer, deskOffice, account, onLogout, openCount }) {
  const { pathname } = useLocation()
  const on = ({ isActive }) => (isActive ? 'active' : '')
  // counts are plain numbers; they turn saffron only when someone has to act on them
  const Count = ({ n, act }) => (n > 0 ? <span className={`count${act ? ' act' : ''}`}>{n}</span> : null)
  return (
    <aside className="side">
      <div className="brand">
        <LogoMark size={28} />
        <span className="word">
          <span className="hi" lang="hi">अर्ज़ी</span>
          <span className="en">Arzi, Lucknow district</span>
        </span>
      </div>
      <nav className="nav" aria-label="Console">
        <NavLink to="/" className={() => (pathname === '/' || pathname.startsWith('/issues') ? 'active' : '')}>
          Priority queue
          <Count n={openCount} />
        </NavLink>
        {!deskOffice && (
          <NavLink to="/review" className={on}>
            Human review
            <Count n={reviewCount} act />
          </NavLink>
        )}
        <NavLink to="/incidents" className={on}>
          Connected problems
          <Count n={incidentCount} act />
        </NavLink>
        <NavLink to="/alerts" className={on}>
          Alerts
          <Count n={alertCount} act />
        </NavLink>
        <div className="sep" />
        <NavLink to="/map" className={on}>
          Hotspot map
        </NavLink>
        <NavLink to="/analytics" className={on}>
          Analytics
        </NavLink>
        <NavLink to="/audit" className={on}>
          Audit log
        </NavLink>
        <div className="sep" />
        <NavLink to="/demo" className={on}>
          Demo tools
        </NavLink>
      </nav>
      <div className="jur">
        <span className="who">Signed in as</span>
        <b>{officer.name}</b>
        {account?.role === 'desk' || !account ? (
          deskOffice ? (
            <span className="desk-name" title={deskOffice.name_en}>
              {deskOffice.short_en} desk
            </span>
          ) : (
            'District grievance cell, Lucknow'
          )
        ) : (
          <>
            District grievance cell, Lucknow
            {deskOffice && (
              <span className="desk-name" title={deskOffice.name_en}>
                Viewing the {deskOffice.short_en} desk
              </span>
            )}
          </>
        )}
        {account?.demo && <span className="tag-demo">Demo account</span>}
        <span className="syn">All data shown is synthetic</span>
        {account && (
          <button className="out" onClick={onLogout}>
            Log out
          </button>
        )}
      </div>
    </aside>
  )
}

function TopBar({ health, officer, onOfficer, offices, deskOffice, account, onLogout }) {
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
      {deskOffice && (
        <span
          className="desk-chip"
          title={account?.role === 'desk' ? "Your account's office: the console shows its issues only." : "The console shows this office's issues only. Change it from the officer button."}
        >
          Desk: {deskOffice.short_en}
        </span>
      )}
      {health &&
        (health.llm ? (
          <span className="engine" title={`Embeddings: ${health.embedder}`}>
            AI reading: {health.llm_model}
          </span>
        ) : (
          <span className="engine off" title="No AI key is set, so extraction uses the keyword rules and local matching">
            AI offline: keyword rules
          </span>
        ))}
      <button
        className="av"
        onClick={() => {
          setDraft(officer)
          setOpen((v) => !v)
        }}
        title={account ? 'Account' : 'Change officer'}
        aria-label={account ? 'Account' : 'Change officer'}
      >
        {initials(officer.name.replace(/\(.*?\)/g, ''))}
      </button>
      {open && account && (
        <div className="pop">
          <b>{account.name}</b>
          <div className="sm slate" style={{ marginTop: 2 }}>
            {account.role === 'desk' ? `${deskOffice?.short_en || account.office_id} desk officer` : 'District grievance cell: every office'}
            {account.demo ? ', demo account' : ''}
          </div>
          {account.role === 'desk' ? (
            <div className="sm slate" style={{ marginTop: 10, maxWidth: 300 }}>
              Your account works at this office. It sees and changes that office's issues only.
            </div>
          ) : (
            <>
              <label className="lbl" htmlFor="officer-desk" style={{ marginTop: 12 }}>
                View one desk
              </label>
              <select id="officer-desk" className="inp" value={draft.desk || ''} onChange={(e) => setDraft({ ...draft, desk: e.target.value })}>
                <option value="">All offices</option>
                {[...offices]
                  .sort((a, b) => (a.short_en || '').localeCompare(b.short_en || ''))
                  .map((o) => (
                    <option key={o.office_id} value={o.office_id}>
                      {o.short_en}
                    </option>
                  ))}
              </select>
            </>
          )}
          <div className="row" style={{ marginTop: 12, justifyContent: 'flex-end' }}>
            <button className="btn b-out b-sm" onClick={onLogout}>
              Log out
            </button>
            {account.role !== 'desk' && (
              <button
                className="btn b-pri b-sm"
                onClick={() => {
                  onOfficer({ ...officer, desk: draft.desk || '' })
                  setOpen(false)
                }}
              >
                Show
              </button>
            )}
          </div>
        </div>
      )}
      {open && !account && (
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
          <label className="lbl" htmlFor="officer-desk" style={{ marginTop: 10 }}>
            Desk
          </label>
          <select id="officer-desk" className="inp" value={draft.desk || ''} onChange={(e) => setDraft({ ...draft, desk: e.target.value })}>
            <option value="">District grievance cell (all offices)</option>
            {[...offices]
              .sort((a, b) => (a.short_en || '').localeCompare(b.short_en || ''))
              .map((o) => (
                <option key={o.office_id} value={o.office_id}>
                  {o.short_en}
                </option>
              ))}
          </select>
          <div className="sm slate" style={{ marginTop: 6, maxWidth: 300 }}>
            A desk shows one office's issues and lets it change only those. It is a view, not a login.
          </div>
          <div className="row" style={{ marginTop: 12, justifyContent: 'flex-end' }}>
            <button className="btn b-out b-sm" onClick={() => setOpen(false)}>
              Cancel
            </button>
            <button
              className="btn b-pri b-sm"
              onClick={() => {
                onOfficer({ name: draft.name.trim() || 'Nodal officer', token: draft.token.trim(), desk: draft.desk || '' })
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
