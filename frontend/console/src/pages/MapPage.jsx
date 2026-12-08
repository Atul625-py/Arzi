import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import L from 'leaflet'
import { api } from '../api.js'
import { useData } from '../data.js'
import { usePoll } from '../hooks.js'
import { Icon } from '../icons.jsx'
import { ApiDown, Pr } from '../ui.jsx'
import { shortOffice } from '../format.js'

// the console's signal colours: red for danger, saffron for urgent, steel for the rest, dim for low
const COLOR = { P0: '#EF6351', P1: '#E9A23B', P2: '#8DB6DE', P3: '#7D899D' }
const WINDOWS = [
  [1, '24 h'],
  [7, '7 days'],
  [30, '30 days'],
]
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])

function popupHtml(i) {
  const n = i.member_count
  return `<div class="pop-t">${esc(i.label)}</div><div>${esc(i.place_name || '')}</div>
    <div>${n} complaint${n === 1 ? '' : 's'}, ${esc(i.priority)}, ${esc(shortOffice(i.office))}</div>
    <a href="#/issues/${encodeURIComponent(i.id)}">Open issue</a>`
}

export default function MapPage() {
  const [days, setDays] = useState(7)
  const { officer } = useData()
  const { data, error } = usePoll(() => api.map(days), [days, officer.desk], 15000)
  const [hidden, setHidden] = useState(() => new Set())
  const [tilesDown, setTilesDown] = useState(false)
  const [zoom, setZoom] = useState(11)
  const box = useRef(null)
  const map = useRef(null)
  const layer = useRef(null)
  const fitted = useRef(false)

  useEffect(() => {
    const m = L.map(box.current, { zoomControl: true }).setView([26.86, 80.95], 11)
    let errors = 0
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    })
      .on('tileerror', () => {
        errors += 1
        if (errors === 4) setTilesDown(true)
      })
      .on('tileload', () => setTilesDown(false))
      .addTo(m)
    layer.current = L.layerGroup().addTo(m)
    m.on('zoomend', () => setZoom(m.getZoom()))
    map.current = m
    return () => {
      m.remove()
      map.current = null
      layer.current = null
      fitted.current = false
    }
  }, [])

  const issues = useMemo(() => data?.issues || [], [data])
  const cats = useMemo(() => {
    const mm = new Map()
    for (const i of issues) mm.set(i.category, { label: i.category_label, n: (mm.get(i.category)?.n || 0) + i.member_count })
    return [...mm.entries()].sort((a, b) => b[1].n - a[1].n)
  }, [issues])
  const shown = useMemo(() => issues.filter((i) => !hidden.has(i.category)), [issues, hidden])

  useEffect(() => {
    const g = layer.current
    const m = map.current
    if (!g || !m || !data) return
    g.clearLayers()
    for (const p of data.points) {
      if (hidden.has(p.category)) continue
      L.circleMarker([p.lat, p.lon], { radius: 3, stroke: false, fillColor: '#8DB6DE', fillOpacity: 0.3, interactive: false }).addTo(g)
    }
    // Labels stay on only when zoomed in far enough for them not to pile up; emergencies are always labelled.
    const labelled = new Set(
      [...shown]
        .sort((a, b) => b.member_count - a.member_count)
        .slice(0, 4)
        .map((i) => i.id),
    )
    const order = [...shown].sort((a, b) => (a.priority === 'P0') - (b.priority === 'P0') || b.member_count - a.member_count)
    for (const i of order) {
      const c = COLOR[i.priority] || COLOR.P3
      L.circleMarker([i.lat, i.lon], { radius: 7 + Math.sqrt(i.member_count) * 6, color: c, weight: 2.5, fillColor: c, fillOpacity: 0.22 })
        .bindTooltip(`<b>${esc(i.place_name || '')}</b> ${esc(i.label)}, ${i.member_count}`, {
          direction: 'right',
          offset: [10, 0],
          className: 'tip',
          permanent: i.priority === 'P0' || (zoom >= 13 && labelled.has(i.id)),
        })
        .bindPopup(popupHtml(i))
        .addTo(g)
    }
    if (!fitted.current && shown.length) {
      m.fitBounds(L.latLngBounds(shown.map((i) => [i.lat, i.lon])).pad(0.3), { maxZoom: 13 })
      fitted.current = true
    }
  }, [data, shown, hidden, zoom])

  const top = [...shown].sort((a, b) => b.member_count - a.member_count).slice(0, 6)
  const biggest = top[0]

  function toggle(id) {
    setHidden((h) => {
      const n = new Set(h)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  }

  return (
    <div className="with-rail">
      <div className="col">
        <div className="row between wrap" style={{ alignItems: 'flex-end' }}>
          <div>
            <h1 className="h1">
              Hotspots
              <span className="hi" lang="hi">समस्याओं का नक्शा</span>
            </h1>
            <p className="sub">
              Lucknow district. Each circle is one issue, not one complaint; its size is the number of linked complaints. Hover a circle for its
              name, or zoom in to see labels.
            </p>
          </div>
          <div className="seg" role="group" aria-label="Time window">
            {WINDOWS.map(([v, l]) => (
              <button key={v} className={days === v ? 'on' : ''} onClick={() => setDays(v)}>{l}</button>
            ))}
          </div>
        </div>
        {error && !data && <div style={{ marginTop: 14 }}><ApiDown error={error} /></div>}
        <div className="row wrap gap6" style={{ margin: '14px 0 12px' }}>
          {cats.map(([id, c]) => (
            <button key={id} className={`chip ${hidden.has(id) ? 'c-gy' : 'c-cy'}`} onClick={() => toggle(id)} aria-pressed={!hidden.has(id)}>
              {!hidden.has(id) && <Icon name="check" size={12} sw={2.4} />}
              {c.label} <span className="mono">{c.n}</span>
            </button>
          ))}
        </div>
        <div className="card" style={{ padding: 6 }}>
          <div className="mapwrap">
            <div ref={box} style={{ position: 'absolute', inset: 0 }} />
            {tilesDown && <div className="map-note">Map tiles need internet. The issues are still placed correctly.</div>}
          </div>
        </div>
      </div>

      <aside className="rail">
        <div className="card pad">
          <div className="sec-t">Top issues by linked complaints</div>
          {top.length === 0 && <div className="sm slate">No open issues in this window.</div>}
          {top.map((i, k) => (
            <Link key={i.id} to={`/issues/${i.id}`} className={`row ${k ? 'rvi' : ''}`} style={{ alignItems: 'center' }}>
              <Pr p={i.priority} />
              <div className="grow">
                <div className="t1" style={{ fontSize: 13.5 }}>{i.place_name}</div>
                <div className="sm slate">{i.label}</div>
              </div>
              <span className="row gap6">
                <b>{i.member_count}</b>
              </span>
            </Link>
          ))}
        </div>
        {biggest && (
          <div className="card pad">
            <div className="sec-t">Largest issue in this window</div>
            <div style={{ fontSize: 13.5, lineHeight: 1.55 }}>
              {biggest.label} in {biggest.place_name}: {biggest.member_count} complaints over {Math.max(1, Math.round(biggest.age_hours))} hours
              {biggest.vulnerable_count ? `, ${biggest.vulnerable_count} mentioning vulnerable people` : ''}.
            </div>
          </div>
        )}
        <div className="card pad">
          <div className="sec-t">Legend</div>
          <div className="lg"><span className="dot" style={{ borderColor: COLOR.P0, background: `${COLOR.P0}33` }} />Emergency (P0)</div>
          <div className="lg"><span className="dot" style={{ borderColor: COLOR.P1, background: `${COLOR.P1}33` }} />High (P1)</div>
          <div className="lg"><span className="dot" style={{ borderColor: COLOR.P2, background: `${COLOR.P2}33` }} />Normal (P2)</div>
          <div className="lg"><span className="dot" style={{ width: 6, height: 6, border: 0, background: COLOR.P2, opacity: 0.6 }} />One complaint</div>
          <div className="sm muted" style={{ marginTop: 6 }}>Coordinates are approximate. All data is synthetic.</div>
        </div>
      </aside>
    </div>
  )
}
