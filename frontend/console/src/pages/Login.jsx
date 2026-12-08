import { useState } from 'react'
import { api } from '../api.js'
import { LogoMark } from '../icons.jsx'

// Officer login (v0.5). Citizens never log in; other systems use API keys.
export default function Login({ health, onLogin, ended }) {
  const [user, setUser] = useState('')
  const [pass, setPass] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const demo = health?.auth?.demo_accounts || []
  const hours = health?.auth?.session_hours || 12

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setErr('')
    try {
      onLogin(await api.login(user.trim(), pass))
    } catch (x) {
      setErr(x.status === 401 ? 'Wrong username or password.' : x.status === 429 ? 'Too many attempts. Wait a minute and try again.' : x.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login">
      <section className="login-intro">
        <div className="brand">
          <LogoMark size={30} />
          <span className="word">
            <span className="hi" lang="hi">अर्ज़ी</span>
            <span className="en">Arzi, Lucknow district</span>
          </span>
        </div>
        <div>
          <p className="say">Every complaint read, routed and answered.</p>
          <p className="say-hi" lang="hi">हर शिकायत पढ़ी जाए, सही विभाग तक पहुँचे, और जवाब मिले।</p>
        </div>
        <p className="foot">
          The officer console of the district grievance cell and its departments. Citizens file complaints from the Arzi app
          and never log in here.
        </p>
      </section>
      <div className="login-col">
        <form className="login-card" onSubmit={submit}>
          <h1>Officer login</h1>
          <p className="sm slate">Your role and office come from your account.</p>
          {ended && <div className="note sa">Your session has ended. Log in again.</div>}
          <label className="lbl" htmlFor="login-user">Username</label>
          <input id="login-user" className="inp" autoComplete="username" autoFocus value={user} onChange={(e) => setUser(e.target.value)} />
          <label className="lbl" htmlFor="login-pass">Password</label>
          <input
            id="login-pass"
            className="inp"
            type="password"
            autoComplete="current-password"
            value={pass}
            onChange={(e) => setPass(e.target.value)}
          />
          {err && (
            <div className="note al" role="alert">
              {err}
            </div>
          )}
          <button className="btn b-pri" type="submit" disabled={busy || !user.trim() || !pass}>
            {busy ? 'Checking…' : 'Log in'}
          </button>
          <p className="sm muted" style={{ marginTop: 10 }}>
            A session ends after {hours} hours, or when you log out.
          </p>
        </form>
        {demo.length > 0 && (
          <div className="login-demo">
            <b>Demo accounts</b>
            <p>
              For the hackathon demo only; all data is synthetic. The password is <code>arzi-demo</code>. Choose an account to
              fill the form.
            </p>
            <ul>
              {demo.map((d) => (
                <li key={d.username}>
                  <button
                    type="button"
                    className="btn b-out b-sm"
                    onClick={() => {
                      setUser(d.username)
                      setPass('arzi-demo')
                    }}
                  >
                    {d.username}
                  </button>
                  <span>{d.role === 'desk' ? `${d.office} desk` : 'District grievance cell (nodal officer)'}</span>
                </li>
              ))}
            </ul>
            <p className="sm muted">
              An administrator turns these off with <code>ARZI_DEMO_ACCOUNTS=0</code> and adds real accounts with{' '}
              <code>python -m arzi.accounts add</code>.
            </p>
          </div>
        )}
      </div>
    </div>
  )
}
