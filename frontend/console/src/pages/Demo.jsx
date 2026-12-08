import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useData } from '../data.js'
import { Icon } from '../icons.jsx'
import { Chip, Masked, Pr, useToast } from '../ui.jsx'
import { LANE, LANG, shortOffice } from '../format.js'

// Synthetic scripted complaints for rehearsals. The phone number is a placeholder.
const SCRIPTS = [
  ['Water outage (Hinglish)', 'Gomti Nagar mein chaar din se paani nahi aa raha hai. Kai gharon mein paani ki supply band hai aur buzurg logon ko bahut dikkat ho rahi hai. Mera number 98765 43210 hai.'],
  ['Live wire (emergency)', 'Charbagh ke paas sadak par bijli ka taar gira hua hai, log wahan se guzar rahe hain'],
  ['Village drain (Hindi)', 'ग्राम रसूलपुर, प्राथमिक विद्यालय के पास नाली दो हफ़्ते से बंद है। पानी भर गया है, मच्छर बहुत हो गए हैं और स्कूल के बच्चे बीमार पड़ रहे हैं।'],
  ['Letter with two problems', 'सेवा में, श्रीमान अधिशासी अभियंता, जलकल विभाग। महोदय, विनय खण्ड गोमती नगर में चार दिन से पानी नहीं आ रहा है। गली की स्ट्रीट लाइट भी ख़राब है। कृपया शीघ्र कार्यवाही करें। प्रार्थी: रामकिशोर मो. 9876543210'],
  ['Place missing', 'Teen din se bijli nahi hai, bachche pareshan hain'],
  ['Court case (redirect)', 'Mere bhai ka high court mein case chal raha hai, uski tareekh jaldi lagwa dijiye'],
]

export default function Demo() {
  const { health, refreshAll } = useData()
  const toast = useToast()
  const [text, setText] = useState(SCRIPTS[0][1])
  const [draft, setDraft] = useState(null)
  const [ack, setAck] = useState(null)
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState(false)
  const [armed, setArmed] = useState(false)

  async function run(fn) {
    setBusy(true)
    try {
      await fn()
    } catch (e) {
      toast(e.message, 'err')
    } finally {
      setBusy(false)
    }
  }

  const analyse = () =>
    run(async () => {
      setAck(null)
      setAnswer('')
      const d = await api.draftText(text)
      setDraft(d)
      if (d.ticket_no) refreshAll() // emergencies are filed at once
    })
  const reply = () =>
    run(async () => {
      setDraft(await api.answer(draft.draft_id, draft.followup.field, answer))
    })
  const file = (insist = false) =>
    run(async () => {
      setAck(await api.confirm(draft.draft_id, insist))
      refreshAll()
    })
  const seed = () =>
    run(async () => {
      const r = await api.seed()
      toast(`Filed ${r.filed} synthetic complaints through the real pipeline.`)
      refreshAll()
    })
  const reset = () => {
    if (!armed) {
      setArmed(true)
      setTimeout(() => setArmed(false), 4000)
      return
    }
    run(async () => {
      await api.reset()
      setArmed(false)
      setDraft(null)
      setAck(null)
      toast('Database cleared.')
      refreshAll()
    })
  }

  const h = health.data

  return (
    <div className="with-rail">
      <div className="col">
        <h1 className="h1">
          Demo tools
          <span className="hi" lang="hi">डेमो</span>
        </h1>
        <p className="sub">
          For rehearsals: file a complaint exactly as a citizen would, through the real pipeline, and watch it appear in the queue. The
          citizen app itself is at{' '}
          <a href="/app/" target="_blank" rel="noreferrer" style={{ textDecoration: 'underline' }}>
            /app
          </a>
          ; open it in a phone-sized window.
        </p>

        <div className="card pad" style={{ marginTop: 18 }}>
          <div className="sec-t">File a complaint as a citizen</div>
          <div className="row wrap gap6" style={{ marginBottom: 10 }}>
            {SCRIPTS.map(([label, t]) => (
              <button key={label} className={`chip c-gy ${text === t ? 'on' : ''}`} onClick={() => { setText(t); setDraft(null); setAck(null) }}>
                {label}
              </button>
            ))}
          </div>
          <textarea className="inp" value={text} onChange={(e) => setText(e.target.value)} aria-label="Complaint text" style={{ minHeight: 100 }} />
          <div className="row" style={{ marginTop: 10, justifyContent: 'flex-end' }}>
            <button className="btn b-sa" disabled={busy || !text.trim()} onClick={analyse}>
              <Icon name="spark" size={16} />
              Send to Arzi
            </button>
          </div>
        </div>

        {draft && (
          <div className="card pad" style={{ marginTop: 14 }}>
            <div className="row wrap gap6">
              <span className="sec-t" style={{ margin: 0 }}>What Arzi understood</span>
              <div className="grow" />
              <Chip kind={(LANE[draft.lane] || [])[1] || 'gy'}>{(LANE[draft.lane] || [draft.lane])[0]}</Chip>
              <Pr p={draft.priority} />
              <Chip>{draft.extraction_source === 'llm' ? 'AI model' : 'Keyword rules'}</Chip>
              <Chip>{LANG[draft.language] || draft.language}</Chip>
            </div>
            <div style={{ marginTop: 12 }}><Masked text={draft.text_masked} /></div>

            {draft.emergency && (
              <div className="note al" style={{ marginTop: 12 }}>
                <b>{draft.emergency.message_en}</b>
                <div style={{ marginTop: 4 }}>{draft.emergency.message_hi}</div>
                <div className="row wrap gap6" style={{ marginTop: 8 }}>
                  {draft.emergency.contacts.map((c) => (
                    <Chip key={c.number} kind="al" icon="phone">{c.number} {c.label_en}</Chip>
                  ))}
                </div>
              </div>
            )}

            <div className="sec-t" style={{ marginTop: 14 }}>Read-back shown to the citizen</div>
            <div className="readback">{draft.readback.speak_hi}</div>
            <table className="tb" style={{ marginTop: 10 }}>
              <thead>
                <tr><th>Problem</th><th>Place</th><th>Office</th><th>Priority</th></tr>
              </thead>
              <tbody>
                {draft.readback.items.map((i, k) => (
                  <tr key={k}>
                    <td>{i.problem_en}</td>
                    <td>{i.place_en || <span className="saffron">Not recognised</span>}</td>
                    <td>{i.office_en ? shortOffice({ name_en: i.office_en }) : <span className="saffron">{i.office_note_en}</span>}</td>
                    <td><Pr p={i.priority} /></td>
                  </tr>
                ))}
              </tbody>
            </table>

            {draft.followup && !draft.ticket_no && (
              <div className="note sa" style={{ marginTop: 12 }}>
                <b>One question for the citizen:</b> {draft.followup.hi}
                <div className="sm" style={{ marginTop: 2 }}>{draft.followup.en}</div>
                <div className="row" style={{ marginTop: 8 }}>
                  <input className="inp" value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="For example: Jankipuram" aria-label="Answer" />
                  <button className="btn b-pri" disabled={busy || !answer.trim()} onClick={reply}>Answer</button>
                </div>
              </div>
            )}
            {draft.redirect && !draft.ticket_no && !ack && (
              <div className="note gy" style={{ marginTop: 12 }}>
                <b>This belongs to another channel:</b> {draft.redirect.channel_en}. Arzi only suggests it; the citizen can still file.
                <div className="row" style={{ marginTop: 8, justifyContent: 'flex-end' }}>
                  <button className="btn b-out b-sm" disabled={busy} onClick={() => file(true)}>File anyway</button>
                </div>
              </div>
            )}

            {!draft.ticket_no && !ack && !draft.redirect && (
              <div className="row" style={{ marginTop: 12, justifyContent: 'flex-end' }}>
                <span className="sm slate">The citizen confirms: "हाँ, सही है"</span>
                <button className="btn b-sa" disabled={busy} onClick={() => file(false)}>
                  <Icon name="check" size={16} />
                  Confirm and file
                </button>
              </div>
            )}
            {draft.ticket_no && !ack && (
              <div className="note al" style={{ marginTop: 12 }}>
                Filed immediately as an emergency: <span className="mono">{draft.ticket_no}</span>. Emergencies never wait for the read-back.{' '}
                <Link to="/" style={{ textDecoration: 'underline' }}>See it at the top of the queue</Link>.
              </div>
            )}
          </div>
        )}

        {ack && (
          <div className="card pad" style={{ marginTop: 14 }}>
            <div className="sec-t">Filed</div>
            <div className="ticket">{ack.ticket_no}</div>
            {ack.items.map((i) => (
              <div key={i.item_id} className="row wrap gap6" style={{ marginTop: 10 }}>
                <Pr p={i.priority} />
                <span className="t1">{i.problem_en}</span>
                <span className="slate">to {i.office ? shortOffice(i.office) : 'a reviewer'}</span>
                {i.issue_id && (
                  <Link className="chip c-cy" to={`/issues/${i.issue_id}`}>
                    <Icon name="cluster" size={13} />
                    {i.issue_id}
                    {i.others_reported ? `, ${i.others_reported} others reported this` : ''}
                  </Link>
                )}
                {i.status === 'needs_review' && <Link className="chip c-sa" to="/review">Waiting for review</Link>}
              </div>
            ))}
            {ack.message_hi && (
              <>
                <div className="sec-t" style={{ marginTop: 14 }}>SMS to the citizen (simulated)</div>
                <div className="sms">{ack.message_hi}</div>
              </>
            )}
          </div>
        )}
      </div>

      <aside className="rail">
        <div className="card pad">
          <div className="sec-t">Database</div>
          {h && h.admin_tools === false ? (
            <div className="sm slate">
              Loading and clearing data are turned off on this public server, because anyone can log in with the demo accounts. The
              synthetic demo data is loaded again whenever the server restarts.
            </div>
          ) : (
            <>
              <div className="sm slate" style={{ marginBottom: 10 }}>Load 27 synthetic complaints, backdated over four days, so every screen has data.</div>
              <div className="row wrap gap6">
                <button className="btn b-pri b-sm" disabled={busy} onClick={seed}>
                  <Icon name="refresh" size={14} />
                  Load demo complaints
                </button>
                <button className={`btn b-sm ${armed ? 'b-al' : 'b-out'}`} disabled={busy} onClick={reset}>
                  <Icon name="trash" size={14} />
                  {armed ? 'Click again to clear' : 'Clear everything'}
                </button>
              </div>
            </>
          )}
        </div>
        <div className="card pad">
          <div className="sec-t">System</div>
          {h ? (
            <div className="kv">
              <div><span>Understanding</span><b>{h.llm ? `${h.ai?.provider === 'gemini' ? 'Gemini' : 'OpenAI'} ${h.llm_model}` : 'Keyword rules (no API key)'}</b></div>
              <div><span>Matching</span><b>{h.embedder}</b></div>
              <div><span>Complaints</span><b>{h.counts.complaints}</b></div>
              <div><span>Issues</span><b>{h.counts.issues}</b></div>
              <div><span>Learned examples</span><b>{h.counts.examples}</b></div>
              <div><span>AI calls (cached)</span><b>{h.llm_stats.calls} ({h.llm_stats.cache_hits})</b></div>
              <div><span>Tokens in / out</span><b>{h.llm_stats.input_tokens} / {h.llm_stats.output_tokens}</b></div>
            </div>
          ) : (
            <div className="sm slate">Waiting for the API.</div>
          )}
        </div>
        <div className="card pad navy">
          <div className="sec-t">For the live demo</div>
          <div className="rv-d">
            {h && h.admin_tools === false ? '1. The demo complaints are already loaded.' : '1. Clear, then load the demo complaints.'} 2. File the water outage: it joins the Gomti Nagar issue. 3. File the live wire: it goes to
            the top of the queue. 4. In Human review, decide one held complaint (route it, or split one that names two problems). 5. Open the
            Gomti Nagar issue and post one update to everyone.
          </div>
        </div>
      </aside>
    </div>
  )
}
