// Evidence (v0.5): the words behind each decision, highlighted in the citizen's own (masked) text; the facts Arzi
// used, with "Not said" instead of a guess; how danger words were read; the responsibility rule and its source.

const FIELD = {
  category: { label: 'Problem', cls: 'ev-prob' },
  subcategory: { label: 'Problem', cls: 'ev-prob' },
  ask: { label: 'What they want done', cls: 'ev-prob' },
  place: { label: 'Place', cls: 'ev-place' },
  duration: { label: 'Since', cls: 'ev-time' },
  scale: { label: 'People affected', cls: 'ev-scale' },
  vulnerable: { label: 'Vulnerable people', cls: 'ev-vul' },
  road_type: { label: 'Kind of road', cls: 'ev-road' },
}
const SCALE = { individual: 'One household', several_households: 'Several households', neighbourhood: 'A whole lane, colony or village' }
const ROAD = {
  lane: 'Lane or colony road',
  main_road: 'Main road',
  highway: 'Highway (national or state not said)',
  national_highway: 'National highway',
  state_highway: 'State highway',
  village_road: 'Road to or between villages',
}
const CONTEXT = { current: 'happening now', possible: 'possible, not yet', past: 'in the past or over', denied: 'denied' }
const FACT = { road_type: 'the kind of road' }
const LEGEND = [
  ['ev-prob', 'Problem'],
  ['ev-place', 'Place'],
  ['ev-time', 'Since'],
  ['ev-scale', 'People affected'],
  ['ev-vul', 'Vulnerable'],
  ['ev-road', 'Road'],
  ['ev-danger', 'Danger'],
  ['ev-ctx', 'Read in context'],
]

function findAll(text, quote) {
  const out = []
  if (!quote || !text) return out
  const t = text.toLowerCase()
  const q = quote.toLowerCase()
  let i = t.indexOf(q)
  while (i !== -1) {
    out.push([i, i + q.length])
    i = t.indexOf(q, i + q.length)
  }
  return out
}

function marksFor(text, ex, place, safety) {
  const marks = []
  for (const e of ex?.evidence || []) {
    const f = FIELD[e.field]
    if (!f) continue
    for (const [s, end] of findAll(text, e.quote)) marks.push({ s, e: end, cls: f.cls, title: `${f.label}: "${e.quote}"` })
  }
  if (place?.query) for (const [s, end] of findAll(text, place.query)) marks.push({ s, e: end, cls: 'ev-place', title: `Place: ${place.name || place.query}` })
  for (const h of safety?.hits || []) {
    const ctx = CONTEXT[h.context] || h.context
    if (h.marker && h.marker !== h.quote) {
      for (const [s, end] of findAll(text, h.marker)) marks.push({ s, e: end, cls: 'ev-ctx', title: `${h.label_en}: read as ${ctx}` })
    }
    for (const [s, end] of findAll(text, h.quote)) {
      marks.push({ s, e: end, cls: h.context === 'current' ? 'ev-danger' : 'ev-danger soft', title: `${h.label_en}: ${ctx}` })
    }
  }
  for (const z of safety?.hazards || []) for (const [s, end] of findAll(text, z.quote)) marks.push({ s, e: end, cls: 'ev-danger soft', title: z.label_en })
  if (safety?.people) for (const [s, end] of findAll(text, safety.people)) marks.push({ s, e: end, cls: 'ev-vul', title: 'People next to the hazard' })
  marks.sort((a, b) => a.s - b.s || b.e - b.s - (a.e - a.s))
  const kept = []
  let end = -1
  for (const m of marks) {
    if (m.s >= end) {
      kept.push(m)
      end = m.e
    }
  }
  return kept
}

function withTokens(str, key) {
  return str.split(/(\[[A-Z]+_\d+\])/g).map((p, i) =>
    /^\[[A-Z]+_\d+\]$/.test(p) ? (
      <span key={`${key}-${i}`} className="tok" title="Masked before any model saw it">
        {p}
      </span>
    ) : (
      p
    ),
  )
}

export function EvidenceText({ text, ex, place, safety }) {
  const marks = marksFor(text || '', ex, place, safety)
  const out = []
  let at = 0
  marks.forEach((m, k) => {
    if (m.s > at) out.push(...withTokens(text.slice(at, m.s), `t${k}`))
    out.push(
      <mark key={`m${k}`} className={`ev ${m.cls}`} title={m.title}>
        {withTokens(text.slice(m.s, m.e), `m${k}`)}
      </mark>,
    )
    at = m.e
  })
  if (at < (text || '').length) out.push(...withTokens(text.slice(at), 'end'))
  return (
    <>
      <div className="said ev-text">{out}</div>
      <div className="ev-legend">
        {LEGEND.map(([cls, label]) => (
          <span key={cls}>
            <i className={`ev ${cls}`} /> {label}
          </span>
        ))}
      </div>
    </>
  )
}

function quotes(ex, ...fields) {
  return (ex?.evidence || []).filter((e) => fields.includes(e.field)).map((e) => e.quote)
}

function Said({ q }) {
  if (!q?.length) return null
  return <div className="sm slate ev-q">“{q.join('”, “')}”</div>
}

export function Facts({ ex, place, safety, problem, asked = [] }) {
  const answered = new Set((asked || []).filter((a) => a.answer !== 'skip').map((a) => a.question))
  const fromAnswer = (q) => (answered.has(q) ? <div className="sm cyan">From the citizen's answer</div> : null)
  const rows = [
    ['Problem', problem && problem !== 'Problem not clear' ? problem : null, <Said q={quotes(ex, 'category', 'subcategory')} />],
    [
      'Place',
      place?.name ? `${place.name}${place.area_type && place.area_type !== 'unknown' ? ` (${place.area_type})` : ''}` : null,
      place?.query ? <Said q={[place.query]} /> : null,
    ],
    ['Since', ex?.duration_days ? `${ex.duration_days < 1 ? 'today' : `${ex.duration_days} day${ex.duration_days === 1 ? '' : 's'}`}` : null, <>
      <Said q={quotes(ex, 'duration')} />
      {fromAnswer('since')}
    </>],
    ['People affected', ex?.scale && ex.scale !== 'unknown' ? SCALE[ex.scale] : null, <>
      <Said q={quotes(ex, 'scale')} />
      {fromAnswer('scope')}
    </>],
    ['Vulnerable people', ex?.vulnerable?.length ? ex.vulnerable.join(', ') : null, <>
      <Said q={quotes(ex, 'vulnerable')} />
      {fromAnswer('vulnerable')}
    </>],
  ]
  if (ex?.category === 'roads') {
    rows.push(['Kind of road', ex.road_type ? ROAD[ex.road_type] : null, <>
      <Said q={quotes(ex, 'road_type')} />
      {fromAnswer('road_type')}
    </>])
  }
  const hits = safety?.hits || []
  return (
    <div className="facts">
      {rows.map(([k, v, q]) => (
        <div key={k}>
          <span>{k}</span>
          <div>
            <b className={v ? '' : 'notsaid'}>{v || 'Not said'}</b>
            {q}
          </div>
        </div>
      ))}
      <div>
        <span>Danger</span>
        <div>
          {hits.length === 0 && !safety?.hazards?.length && <b className="notsaid">None mentioned</b>}
          {hits.map((h, k) => (
            <div key={k}>
              <b className={h.context === 'current' ? 'alarm-t' : ''}>
                {h.label_en}: {CONTEXT[h.context] || h.context}
              </b>
              <div className="sm slate">
                “{h.quote}”{h.marker && h.marker !== h.quote ? `, decided by “${h.marker}”` : h.context === 'current' ? ', nothing says otherwise' : ''}
              </div>
            </div>
          ))}
          {(safety?.hazards || []).map((z) => (
            <div key={z.rule}>
              <b>Hazard: {z.label_en}</b>
              <div className="sm slate">“{z.quote}”{safety.people ? `, people next to it: “${safety.people}”` : ''}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

export function Asked({ asked }) {
  if (!asked?.length) return null
  return (
    <div className="asked">
      <div className="sec-t" style={{ marginTop: 12 }}>Arzi asked the citizen</div>
      {asked.map((a) => (
        <div key={a.id} className="rvi">
          <div>
            {a.text_en} <b>{a.answer_en}</b>
          </div>
          {a.why_en && <div className="sm slate">Why it asked: {a.why_en}</div>}
        </div>
      ))}
    </div>
  )
}

export function RuleCard({ rule }) {
  if (!rule) return null
  return (
    <div className="card pad">
      <div className="row between">
        <span className="sec-t" style={{ margin: 0 }}>Responsibility rule</span>
        <span className="mono sm">{rule.id}</span>
      </div>
      <div style={{ marginTop: 6 }}>{rule.why}</div>
      <div className={`note ${rule.verified ? 'cy' : 'sa'}`} style={{ marginTop: 8 }}>
        {rule.verified ? 'Rests on a public source.' : 'Not yet confirmed from a public source.'}
      </div>
      {rule.review && (
        <div className="note sa" style={{ marginTop: 6 }}>
          A person confirms this rule before the complaint is sent.
        </div>
      )}
      {rule.depends_on?.length > 0 && (
        <div className="sm slate" style={{ marginTop: 6 }}>
          Depends on {rule.depends_on.map((f) => FACT[f] || f).join(', ')}, which the citizen has not said.
        </div>
      )}
      {rule.note && (
        <div className="sm slate" style={{ marginTop: 6 }}>
          Still to confirm: {rule.note}
        </div>
      )}
      {rule.basis && (
        <details className="sm slate" style={{ marginTop: 6 }}>
          <summary style={{ cursor: 'pointer' }}>What it rests on</summary>
          <div style={{ marginTop: 4 }}>{rule.basis}</div>
        </details>
      )}
    </div>
  )
}

// The plain-language reading of the routing signals; the numbers stay available, in small type.
export function plainSignals(s) {
  if (!s) return ''
  const agree = s.agree ? 'Both signals agree' : 'The two signals disagree'
  const place = s.place ? `place known (${s.place})` : 'place not known'
  return `${agree}; ${place}`
}

// v0.5 adaptive routing: the decision is the list of checks that passed, not a combined score
export function Checks({ checks, title = 'Routing checks' }) {
  if (!checks || !checks.length) return null
  const passed = checks.filter((c) => c.ok).length
  return (
    <div className="card pad checks">
      <div className="sec-t">
        {title}: {passed} of {checks.length} passed
      </div>
      <ul className="checklist">
        {checks.map((c) => (
          <li key={c.id} className={c.ok ? (c.warn ? 'warn' : 'ok') : 'no'}>
            <span className="mark" aria-hidden="true">{c.ok ? (c.warn ? '!' : '✓') : '✗'}</span> {c.text}
          </li>
        ))}
      </ul>
      <div className="sm muted">Sent automatically only when every check passes; otherwise the nodal officer decides.</div>
    </div>
  )
}
