import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api.js'
import { useData } from '../data.js'
import { Icon } from '../icons.jsx'
import { Checks, Asked, EvidenceText, Facts, RuleCard, plainSignals } from '../evidence.jsx'
import { Chip, Empty, Loading, Masked, Pr, useToast } from '../ui.jsx'
import { ago, AREA, CHANNEL_ICON, LANG, num, shortOffice } from '../format.js'

export default function Review() {
  const { review, deskOffice } = useData()
  const [params, setParams] = useSearchParams()
  if (deskOffice)
    return (
      <div>
        <h1 className="h1">
          Human review
          <span className="hi" lang="hi">अधिकारी की जाँच</span>
        </h1>
        <div className="note gy" style={{ marginTop: 14, maxWidth: 720 }}>
          Choosing the office for a complaint Arzi would not route on its own is the district grievance cell's job, so the
          {' '}{deskOffice.short_en} desk does not act here. Switch the desk to the district grievance cell (officer button, top
          right) to review.
        </div>
      </div>
    )
  if (!review.data) return <Loading error={review.error} />
  const items = review.data
  const want = Number(params.get('item'))
  const it = items.find((x) => x.item_id === want) || items[0]

  return (
    <div>
      <h1 className="h1">
          Human review
          <span className="hi" lang="hi">अधिकारी की जाँच</span>
        </h1>
      <p className="sub">
        Complaints the system would not route on its own. Your choice is saved as a labelled example, so similar complaints route
        better next time.
      </p>
      {items.length === 0 ? (
        <div className="card" style={{ marginTop: 18 }}>
          <Empty title="Nothing waiting for review">Every complaint has been routed.</Empty>
        </div>
      ) : (
        <div className="review" style={{ marginTop: 18 }}>
          <div className="rq-list">
            {items.map((x) => (
              <button key={x.item_id} className={`rq ${x.item_id === it.item_id ? 'on' : ''}`} onClick={() => setParams({ item: String(x.item_id) })}>
                <div className="row gap6">
                  <Pr p={x.priority} />
                  <span className="t1" style={{ fontSize: 13.5 }}>{x.label}</span>
                </div>
                {x.place?.name && <div className="sm slate" style={{ marginTop: 6 }}>{x.place.name}</div>}
                <div className="sm muted" style={{ marginTop: 4 }}>{x.reason}</div>
                <div className="row between" style={{ marginTop: 6 }}>
                  <span className="mono sm muted">{x.ticket_no}</span>
                  <span className="sm muted">{ago(x.created_at)}</span>
                </div>
              </button>
            ))}
          </div>
          <Detail key={it.item_id} it={it} onDone={() => setParams({})} />
        </div>
      )}
    </div>
  )
}

function Detail({ it, onDone }) {
  const { cats, offices, refreshAll } = useData()
  const toast = useToast()
  const catById = useMemo(() => Object.fromEntries(cats.map((c) => [c.id, c])), [cats])
  const offById = useMemo(() => Object.fromEntries(offices.map((o) => [o.office_id, o])), [offices])
  const catLabel = (c) => catById[c]?.label_en || (c ? c.replace(/_/g, ' ') : 'Not clear')
  const officesFor = (c) => [...new Set([...(catById[c]?.offices || []), 'dgc_lko'])].filter((id) => offById[id])

  const top3 = it.top3 || []
  const firstCat = it.category || top3.find((o) => o.category)?.category || ''
  const alt = top3.find((o) => o.category && o.category !== (top3[0]?.category || firstCat))
  const [busy, setBusy] = useState(false)
  const [mode, setMode] = useState(null) // null | other | split | ask | contact
  const [note, setNote] = useState('')
  const [oCat, setOCat] = useState(firstCat)
  const [oOff, setOOff] = useState('')
  const [parts, setParts] = useState([
    { category: top3[0]?.category || firstCat, office_id: top3[0]?.office_id || '' },
    { category: alt?.category || '', office_id: alt?.office_id || '' },
  ])
  const [question, setQuestion] = useState(it.followup?.hi || 'कृपया जगह का नाम या पास की कोई जानी-मानी जगह बताइए।')
  const [why, setWhy] = useState('')
  const [phones, setPhones] = useState(null)

  const s = it.signals || {}
  const x = it.extraction || {}
  const masked = (it.text_masked.match(/\[[A-Z]+_\d+\]/g) || []).length

  async function decide(body, done) {
    setBusy(true)
    try {
      const r = await api.decide(it.item_id, { reason: note, ...body })
      toast(body.action === 'ask' ? 'Question sent to the citizen.' : `${done} Saved as a labelled example (${r.examples_in_memory} in memory).`)
      refreshAll()
      if (body.action !== 'ask') onDone()
    } catch (e) {
      toast(e.message, 'err')
    } finally {
      setBusy(false)
    }
  }

  function route(officeId, category) {
    const c = category || it.category || oCat
    if (!c) {
      toast('Choose the problem type first.', 'err')
      setMode('other')
      return
    }
    decide({ action: 'route', office_id: officeId, category: c }, `Sent to ${shortOffice(offById[officeId])}.`)
  }

  async function openContact() {
    if (why.trim().length < 5) {
      toast('Write why you need the number (at least a few words).', 'err')
      return
    }
    try {
      const r = await api.contact(it.item_id, why.trim())
      setPhones(r.phones)
    } catch (e) {
      toast(e.message, 'err')
    }
  }

  const setPart = (k, patch) => setParts((ps) => ps.map((p, n) => (n === k ? { ...p, ...patch } : p)))
  const splitReady = parts.every((p) => p.category && p.office_id) && parts[0].category !== parts[1].category

  return (
    <div>
      <div className="row between" style={{ alignItems: 'flex-end' }}>
        <div>
          <div className="h1" style={{ fontSize: 28 }}>
            {it.label}
            {it.place?.name ? `, ${it.place.name}` : ''}
          </div>
          <div className="row wrap gap6" style={{ marginTop: 10 }}>
            <Chip kind="sa" icon="scale">Needs review</Chip>
            <Pr p={it.priority} />
            <Chip icon="pin">{it.place?.name || 'Place not recognised'}</Chip>
            {it.place?.area_type && it.place.area_type !== 'unknown' && <Chip>{AREA[it.place.area_type]}</Chip>}
            <Chip icon={CHANNEL_ICON[it.channel] || 'type'}>{it.channel === 'photo' ? 'Photo of a letter' : it.channel === 'voice' ? 'Voice note' : 'Typed'}</Chip>
            <Chip>{LANG[it.language] || it.language}</Chip>
          </div>
        </div>
        <span className="mono sm muted">{it.ticket_no}</span>
      </div>

      {it.emergency_cleared && (
        <div className="note gy">
          <b>Was an emergency; an officer cleared it.</b> {it.emergency_cleared.by}: {it.emergency_cleared.reason}. Still urgent
          (P1): choose the office.
        </div>
      )}
      {it.redirect && (
        <div className="note sa" style={{ marginTop: 14 }}>
          <b>The citizen filed this anyway.</b> It looked like: {it.redirect.label_en}. Suggested channel: {it.redirect.channel_en}.
        </div>
      )}
      {it.suggested_issue_id && (
        <div className="note cy" style={{ marginTop: 14 }}>
          Possibly the same problem as <Link to={`/issues/${it.suggested_issue_id}`} style={{ textDecoration: 'underline' }}>{it.suggested_issue_id}</Link>{' '}
          (similarity {num(it.similarity ?? null)}). It will join that issue if you route it to the same office.
        </div>
      )}

      <div className="grid2" style={{ marginTop: 14 }}>
        <div className="stack">
          <div className="card pad">
            <div className="sec-t">What the citizen sent, and the words behind each decision</div>
            <EvidenceText text={it.text_masked} ex={x} place={it.place} safety={it.safety} />
            <div className="sec-t" style={{ marginTop: 14 }}>How Arzi read it</div>
            <Facts ex={x} place={it.place} safety={it.safety} problem={it.label} asked={it.asked} />
            <div className="kv" style={{ marginTop: 8 }}>
              <div><span>Asked for</span><b>{x.ask || 'Not said'}</b></div>
              <div><span>Masked</span><b>{masked} identifier{masked === 1 ? '' : 's'}</b></div>
            </div>
            <Asked asked={it.asked} />
            {it.triage_reasons?.length > 0 && (
              <div className="row wrap gap6" style={{ marginTop: 10 }}>
                {it.triage_reasons.map((r) => <Chip key={r}>{r}</Chip>)}
              </div>
            )}
          </div>

          <div className="card pad">
            <div className="row between">
              <span className="sec-t" style={{ margin: 0 }}>Contact details</span>
              <Icon name="lock" size={16} color="var(--slate)" />
            </div>
            {phones ? (
              <div style={{ marginTop: 8 }}>
                {phones.length ? phones.map((p) => <div key={p} className="ticket" style={{ fontSize: 17 }}>{p}</div>) : <div className="sm slate">No phone number was given.</div>}
                <div className="sm saffron" style={{ marginTop: 6 }}>This view was recorded in the audit log with your reason.</div>
              </div>
            ) : mode === 'contact' ? (
              <div style={{ marginTop: 8 }}>
                <label className="lbl" htmlFor="why">Why do you need the number?</label>
                <input id="why" className="inp" value={why} onChange={(e) => setWhy(e.target.value)} placeholder="For example: to confirm the exact lane" />
                <div className="row" style={{ marginTop: 8, justifyContent: 'flex-end' }}>
                  <button className="btn b-out b-sm" onClick={() => setMode(null)}>Cancel</button>
                  <button className="btn b-pri b-sm" onClick={openContact}>Show number</button>
                </div>
              </div>
            ) : (
              <div className="row between" style={{ marginTop: 8 }}>
                <span className="sm slate">Sealed in the vault. Opening it needs a reason, and every opening is logged.</span>
                <button className="btn b-out b-sm" onClick={() => setMode('contact')}>
                  <Icon name="phone" size={14} />
                  Call citizen
                </button>
              </div>
            )}
          </div>
        </div>

        <div className="stack">
          <Checks checks={it.checks} />
          <RuleCard rule={it.rule} />
          <div className="card pad">
            <div className="sec-t">Why it was not routed automatically</div>
            <div className="plain-signals">{plainSignals(s)}. {it.reason}</div>
            <div className="kv small-nums">
              <div>
                <span>{s.extractor === 'llm' ? 'AI model says' : 'Keyword rules say'}</span>
                <b>{catLabel(s.model_category)} <span className="cyan">{num(s.p_model)}</span></b>
              </div>
              <div>
                <span>Similar past complaints say</span>
                <b>
                  {catLabel(s.knn_category)} <span className="cyan">{num(s.knn_top_share ?? (s.agree ? s.p_knn : null))}</span>
                </b>
              </div>
              {s.model_category && s.knn_category && s.model_category !== s.knn_category && (
                <div>
                  <span>Their support for {catLabel(s.model_category)}</span>
                  <b className="cyan">{num(s.p_knn)}</b>
                </div>
              )}
              <div>
                <span>Place</span>
                <b>{s.place || 'Not recognised'} <span className="cyan">{num(s.place_score)}</span></b>
              </div>
              <div>
                <span>Decision</span>
                <b className="saffron">{it.reason}</b>
              </div>
            </div>

            <div className="sec-t" style={{ marginTop: 16 }}>Suggested offices</div>
            {top3.map((o, k) => (
              <div key={o.office_id} className={`sugg ${k === 0 ? 'first' : ''}`}>
                <span className="n">{k + 1}</span>
                <div className="grow">
                  <div className="t1" style={{ fontSize: 13.5 }}>
                    {o.office_name}
                    {o.verified && <Icon name="check" size={14} color="var(--resolve)" style={{ marginLeft: 6, verticalAlign: -2 }} />}
                  </div>
                  <div className="sm slate">{o.reason}</div>
                  {o.category && o.category !== it.category && (
                    <div className="sm saffron" style={{ marginTop: 2 }}>Changes the problem type to {catLabel(o.category)}</div>
                  )}
                </div>
                <button className={`btn b-sm ${k === 0 ? 'b-pri' : 'b-out'}`} disabled={busy} onClick={() => route(o.office_id, o.category)}>
                  Route
                </button>
              </div>
            ))}

            <div className="row wrap gap6" style={{ marginTop: 12 }}>
              <button className={`btn b-out b-sm ${mode === 'other' ? 'on' : ''}`} onClick={() => setMode(mode === 'other' ? null : 'other')}>Another office</button>
              <button className={`btn b-out b-sm ${mode === 'split' ? 'on' : ''}`} onClick={() => setMode(mode === 'split' ? null : 'split')}>
                <Icon name="merge" size={14} />
                Split into two
              </button>
              <button className={`btn b-out b-sm ${mode === 'ask' ? 'on' : ''}`} onClick={() => setMode(mode === 'ask' ? null : 'ask')}>Ask the citizen</button>
            </div>

            {mode === 'other' && (
              <div className="panel">
                <div className="part">
                  <select className="inp" value={oCat} onChange={(e) => { setOCat(e.target.value); setOOff('') }} aria-label="Problem type">
                    <option value="">Problem type</option>
                    {cats.map((c) => <option key={c.id} value={c.id}>{c.label_en}</option>)}
                  </select>
                  <select className="inp" value={oOff} onChange={(e) => setOOff(e.target.value)} aria-label="Office" disabled={!oCat}>
                    <option value="">Office</option>
                    {officesFor(oCat).map((id) => <option key={id} value={id} title={offById[id].name_en}>{shortOffice(offById[id])}</option>)}
                  </select>
                </div>
                <div className="row" style={{ marginTop: 8, justifyContent: 'flex-end' }}>
                  <button className="btn b-pri b-sm" disabled={busy || !oCat || !oOff} onClick={() => route(oOff, oCat)}>Route</button>
                </div>
              </div>
            )}
            {mode === 'split' && (
              <div className="panel">
                <div className="sm slate" style={{ marginBottom: 8 }}>Each part becomes its own complaint for its own office.</div>
                {parts.map((p, k) => (
                  <div className="part" key={k}>
                    <select className="inp" value={p.category} onChange={(e) => setPart(k, { category: e.target.value, office_id: '' })} aria-label={`Part ${k + 1} problem type`}>
                      <option value="">Part {k + 1}: problem type</option>
                      {cats.map((c) => <option key={c.id} value={c.id}>{c.label_en}</option>)}
                    </select>
                    <select className="inp" value={p.office_id} onChange={(e) => setPart(k, { office_id: e.target.value })} aria-label={`Part ${k + 1} office`} disabled={!p.category}>
                      <option value="">Office</option>
                      {officesFor(p.category).map((id) => <option key={id} value={id} title={offById[id].name_en}>{shortOffice(offById[id])}</option>)}
                    </select>
                  </div>
                ))}
                <div className="row" style={{ marginTop: 8, justifyContent: 'flex-end' }}>
                  <button
                    className="btn b-sa b-sm"
                    disabled={busy || !splitReady}
                    onClick={() => decide({ action: 'split', splits: parts }, `Split between ${shortOffice(offById[parts[0].office_id])} and ${shortOffice(offById[parts[1].office_id])}.`)}
                  >
                    <Icon name="merge" size={14} />
                    Split
                  </button>
                </div>
              </div>
            )}
            {mode === 'ask' && (
              <div className="panel">
                <label className="lbl" htmlFor="q">Question (sent by SMS, simulated in the MVP)</label>
                <input id="q" className="inp" value={question} onChange={(e) => setQuestion(e.target.value)} />
                <div className="row" style={{ marginTop: 8, justifyContent: 'flex-end' }}>
                  <button className="btn b-pri b-sm" disabled={busy || !question.trim()} onClick={() => decide({ action: 'ask', question: question.trim() })}>
                    <Icon name="send" size={14} />
                    Send question
                  </button>
                </div>
              </div>
            )}

            <label className="lbl" htmlFor="note" style={{ marginTop: 14 }}>Note for the audit log (optional)</label>
            <input id="note" className="inp" value={note} onChange={(e) => setNote(e.target.value)} placeholder="For example: village drains are the panchayat's duty" />
          </div>

          {it.similar_decisions?.length > 0 && (
            <div className="card pad">
              <div className="sec-t">Similar past decisions by reviewers</div>
              {it.similar_decisions.map((n, k) => (
                <div key={k} className={k ? 'rvi' : ''}>
                  <div className="sm" style={{ color: '#3a4560' }}>{n.text}</div>
                  <div className="sm slate" style={{ marginTop: 2 }}>
                    {catLabel(n.category)} to {shortOffice(offById[n.office_id])} <span className="slate">({num(n.sim)})</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
