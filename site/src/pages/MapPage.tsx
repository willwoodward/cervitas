import { lazy, startTransition, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Header } from '../components/Layout'
import { Pill, TypeIcon, useTitle } from '../components/ui'
import { ALL_TYPES, streamMapItems } from '../lib/api'
import { TYPE_META, date, dateRange, itemHref, present } from '../lib/format'
import { NI_BOUNDS, addCouncilLines, addIcons, maplibregl, newMap, roadFor, toFC } from '../lib/map'
import type { Item, ItemType } from '../lib/types'
import type { Map3DHandle } from '../components/Map3D'

// The list only draws this many rows at first: rebuilding a long list after every pan was what made
// scrolling the map feel sticky.
const LIST_PAGE = 20

const Map3D = lazy(() => import('../components/Map3D'))
const can3d = (() => { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')) } catch { return false } })()

type When = 'now' | 'week' | 'any'
const WHEN: [When, string][] = [['now', 'Happening now'], ['week', 'Next 7 days'], ['any', 'Any time']]

function whenOk(i: Item, w: When) {
  if (w === 'any') return true
  const now = Date.now(), wk = now + 7 * 864e5
  const s = i.starts_at ? Date.parse(i.starts_at) : null, e = i.ends_at ? Date.parse(i.ends_at) : null
  if (i.type === 'planning') return !!i.published_at && Date.parse(i.published_at) > now - (w === 'now' ? 14 : 30) * 864e5
  if (i.type === 'consultation' || i.type === 'funding') return i.status === 'open'
  if (w === 'now') return i.status === 'current' || (s !== null && s <= now && (e === null || e >= now))
  return (s !== null && s <= wk && (e ?? s) >= now) || i.status === 'current'
}

/** Map notices, growing as each type arrives. `loaded` says which types are in so far. */
function useMapItems() {
  const [state, set] = useState<{ data: Item[] | undefined; loaded: Set<ItemType>; done: boolean; error?: Error }>({ data: undefined, loaded: new Set(), done: false })
  useEffect(() => {
    let alive = true
    streamMapItems((types, items) => {
      if (alive) set((s) => ({ ...s, data: [...(s.data || []), ...items], loaded: new Set([...s.loaded, ...types]) }))
    }).then(() => alive && set((s) => ({ ...s, data: s.data || [], done: true })), (error) => alive && set((s) => ({ ...s, error, done: true })))
    return () => { alive = false }
  }, [])
  return state
}

export default function MapPage() {
  useTitle('Map')
  const [params, setParams] = useSearchParams()
  const el = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const [ready, setReady] = useState(false)
  const [drawn, setDrawn] = useState(false) // the map has actually drawn the notices
  const all = useMapItems()
  const initialTypes = params.get('types')?.split(',').filter((t): t is ItemType => ALL_TYPES.includes(t as ItemType))
  const [types, setTypes] = useState<Set<ItemType>>(new Set(initialTypes?.length ? initialTypes : ALL_TYPES))
  const [when, setWhen] = useState<When>('any')
  const [q, setQ] = useState('')
  const [lines, setLines] = useState(true)
  const linesRef = useRef(lines)
  linesRef.current = lines
  const [inView, setInView] = useState<Item[]>([])
  const [limit, setLimit] = useState(LIST_PAGE) // rows drawn in the list; "Show more" adds another page
  const [hot, setHot] = useState<string | null>(null)
  const [selId, setSelId] = useState<string | null>(params.get('id'))
  const [sheet, setSheet] = useState(false)
  const [more, setMore] = useState(false) // phones: filters folded away so the map stays visible
  const panel = useRef<HTMLElement>(null)
  const [inset, setInset] = useState({ left: 0, bottom: 0 })
  const framed = useRef(false)
  const [three, setThree] = useState(params.get('view') === '3d' && can3d)
  const m3 = useRef<Map3DHandle | null>(null)

  const byId = useMemo(() => new Map((all.data || []).map((i) => [i.id, i])), [all.data])
  // While loading, keep a button for every type still on its way, so the panel doesn't jump about.
  const available = useMemo(() => ALL_TYPES.filter((t) => (all.data || []).some((i) => i.type === t) || (!all.done && !all.loaded.has(t) && t !== 'policing')), [all.data, all.done, all.loaded])
  const counts = useMemo(() => {
    const c: Partial<Record<ItemType, number>> = {}
    for (const i of all.data || []) if (whenOk(i, when)) c[i.type] = (c[i.type] || 0) + 1
    return c
  }, [all.data, when])
  const filtered = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean)
    return (all.data || []).filter((i) => types.has(i.type) && whenOk(i, when) &&
      (!words.length || words.every((w) => `${i.title} ${i.location?.label || ''} ${i.extra?.address || ''} ${i.council?.name || ''}`.toLowerCase().includes(w))))
  }, [all.data, types, when, q])
  const sel = selId ? byId.get(selId) || null : null

  // ---- create map
  useEffect(() => {
    if (!el.current) return
    const map = newMap(el.current)
    mapRef.current = map
    if (import.meta.env.DEV) (window as unknown as { __map: unknown }).__map = map // for local browser tests
    // On phones the panel sits along the bottom, so the controls go top right where they can be reached.
    const corner = window.innerWidth <= 800 ? 'top-right' : 'bottom-right'
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), corner)
    map.addControl(new maplibregl.GeolocateControl({ positionOptions: { enableHighAccuracy: false }, fitBoundsOptions: { maxZoom: 13 } }), corner)
    // Set up as soon as the style is in, not after every base-map tile has loaded, so notices can
    // appear the moment they arrive. Council lines follow when their file does, drawn underneath.
    const setup = () => {
      addIcons(map)
      map.addSource('items', { type: 'geojson', data: toFC([]), cluster: true, clusterRadius: 44, clusterMaxZoom: 13 })
      // Opacity starts at 0 and is raised once notices arrive, so they fade in rather than pop.
      map.addLayer({ id: 'clusters', type: 'circle', source: 'items', filter: ['has', 'point_count'],
        paint: { 'circle-opacity': 0, 'circle-stroke-opacity': 0, 'circle-opacity-transition': { duration: 600, delay: 0 }, 'circle-stroke-opacity-transition': { duration: 600, delay: 0 }, 'circle-radius-transition': { duration: 400, delay: 0 }, 'circle-color': '#2257D6', 'circle-radius': ['step', ['get', 'point_count'], 17, 10, 21, 50, 26, 200, 32], 'circle-stroke-width': 4, 'circle-stroke-color': '#FFFFFF' } })
      map.addLayer({ id: 'cluster-count', type: 'symbol', source: 'items', filter: ['has', 'point_count'],
        layout: { 'text-field': ['get', 'point_count_abbreviated'], 'text-size': 14, 'text-font': ['Noto Sans Bold'] }, paint: { 'text-color': '#FFFFFF', 'text-opacity': 0, 'text-opacity-transition': { duration: 600, delay: 0 } } })
      map.addLayer({ id: 'points', type: 'symbol', source: 'items', filter: ['!', ['has', 'point_count']],
        layout: { 'icon-image': ['concat', 't-', ['get', 'type']], 'icon-size': 1, 'icon-allow-overlap': true }, paint: { 'icon-opacity': 0, 'icon-opacity-transition': { duration: 600, delay: 0 } } })
      // The road a selected roadworks notice is on, in yellow with a dark edge, under the markers.
      map.addSource('road', { type: 'geojson', data: toFC([]) })
      map.addLayer({ id: 'road-casing', type: 'line', source: 'road', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#7A5A00', 'line-opacity': 0.55, 'line-width': ['interpolate', ['linear'], ['zoom'], 11, 7, 16, 16] } }, 'clusters')
      map.addLayer({ id: 'road-line', type: 'line', source: 'road', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#FFC933', 'line-width': ['interpolate', ['linear'], ['zoom'], 11, 4, 16, 11] } }, 'clusters')
      map.addSource('sel', { type: 'geojson', data: toFC([]) })
      map.addLayer({ id: 'sel-halo', type: 'circle', source: 'sel', paint: { 'circle-radius': 30, 'circle-color': '#2257D6', 'circle-opacity': 0.18, 'circle-stroke-color': '#2257D6', 'circle-stroke-width': 2 } }, 'points')
      map.on('click', 'clusters', async (e) => {
        const f = e.features?.[0]
        if (!f) return
        const src = map.getSource('items') as maplibregl.GeoJSONSource
        const z = await src.getClusterExpansionZoom(f.properties!.cluster_id)
        map.easeTo({ center: (f.geometry as GeoJSON.Point).coordinates as [number, number], zoom: z + 0.3 })
      })
      map.on('click', 'points', (e) => { const id = e.features?.[0]?.properties?.id; if (id) setSelId(id) })
      for (const l of ['clusters', 'points']) {
        map.on('mouseenter', l, () => { map.getCanvas().style.cursor = 'pointer' })
        map.on('mouseleave', l, () => { map.getCanvas().style.cursor = '' })
      }
      const near = params.get('near')?.split(',').map(Number)
      if (near && near.length === 2 && near.every(Number.isFinite)) { framed.current = true; map.jumpTo({ center: [near[1], near[0]], zoom: 12.5 }) }
      setReady(true)
      const onData = (e: maplibregl.MapSourceDataEvent) => {
        if (e.sourceId === 'items' && e.isSourceLoaded && map.querySourceFeatures('items').length) { setDrawn(true); map.off('sourcedata', onData) }
      }
      map.on('sourcedata', onData)
      addCouncilLines(map, () => linesRef.current, 'clusters').catch(() => {})
    }
    if (map.isStyleLoaded()) setup()
    else map.once('style.load', setup)
    return () => map.remove()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // ---- keep track of how much of the map the panel covers (left on wide screens, bottom on phones)
  useEffect(() => {
    const p = panel.current
    if (!p) return
    const measure = () => {
      const shell = p.parentElement!.getBoundingClientRect(), r = p.getBoundingClientRect()
      const wide = window.innerWidth > 800
      setInset({ left: wide ? Math.round(r.right - shell.left) : 0, bottom: wide ? 0 : Math.round(shell.bottom - r.top) })
    }
    measure()
    const ro = new ResizeObserver(measure); ro.observe(p); ro.observe(p.parentElement!)
    return () => ro.disconnect()
  }, [])

  // Frame Northern Ireland in the visible part of the map, once, unless a link asked for a place or notice.
  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map || framed.current || selId) return
    if (!inset.left && !inset.bottom) return
    framed.current = true
    map.fitBounds(NI_BOUNDS, { padding: { top: 24, right: 24, left: 24 + inset.left, bottom: 24 + inset.bottom }, duration: 0 })
  }, [ready, inset, selId])

  // ---- data -> map
  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    ;(map.getSource('items') as maplibregl.GeoJSONSource).setData(toFC(filtered))
    if (all.data?.length) {
      for (const [l, props] of [['clusters', ['circle-opacity', 'circle-stroke-opacity']], ['cluster-count', ['text-opacity']], ['points', ['icon-opacity']]] as const)
        for (const prop of props) if (map.getPaintProperty(l, prop) !== 1) map.setPaintProperty(l, prop, 1)
    }
    // Rebuilding the list is the heaviest thing on this page, so it's done as a low-priority update
    // (scrolling and zooming stay smooth) and skipped when the same notices are still in view.
    let last = ''
    const update = () => {
      const b = map.getBounds()
      const next = filtered.filter((i) => i.location && b.contains([i.location.lng, i.location.lat])).slice(0, 200)
      const key = next.map((i) => i.id).join()
      if (key === last) return
      last = key
      startTransition(() => { setInView(next); setLimit(LIST_PAGE) })
    }
    update()
    map.on('moveend', update)
    return () => { map.off('moveend', update) }
  }, [filtered, ready, all.data?.length])

  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    for (const l of ['council-fill', 'council-line']) if (map.getLayer(l)) map.setLayoutProperty(l, 'visibility', lines ? 'visible' : 'none')
  }, [lines, ready])

  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    const focus = sel || (hot ? byId.get(hot) : null)
    ;(map.getSource('sel') as maplibregl.GeoJSONSource).setData(toFC(focus ? [focus] : []))
  }, [sel, hot, ready, byId])

  useEffect(() => {
    const map = mapRef.current
    if (ready && map && !sel) (map.getSource('road') as maplibregl.GeoJSONSource | undefined)?.setData(toFC([]))
  }, [sel, ready])

  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map || !sel?.location) return
    // Roadworks zoom closer, to street level, where the base map includes small streets and their names.
    const z = Math.max(map.getZoom(), sel.type === 'roadworks' ? 15 : 13)
    // Wide screens: the details card is on the right. Phones: it covers the top, the panel the bottom.
    map.easeTo({ center: [sel.location.lng, sel.location.lat], zoom: z, offset: window.innerWidth > 800 ? [(inset.left - 440) / 2, 0] : [0, 40] })
    const p = new URLSearchParams(params); p.set('id', sel.id); setParams(p, { replace: true })
    // Roadworks: colour the road once the map has settled there (its road lines are loaded by then).
    const road = map.getSource('road') as maplibregl.GeoJSONSource
    road.setData(toFC([]))
    if (sel.type === 'roadworks') {
      const draw = () => road.setData(roadFor(map, sel))
      map.once('idle', draw)
      return () => { map.off('idle', draw) }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sel?.id, ready])

  const toggle = (t: ItemType) => setTypes((s) => {
    const n = new Set(s)
    if (n.has(t) && n.size === 1) return new Set(available)
    if (n.size === available.length) return new Set([t])
    n.has(t) ? n.delete(t) : n.add(t)
    return n
  })
  // Until the map can say what's in view, list from the data directly.
  const shown = three || !ready ? filtered.filter((i) => i.location).slice(0, 200) : inView
  const loadingNow = !all.done
  const status = !all.data ? 'Loading notices…' : three || !ready ? `${filtered.length.toLocaleString('en-GB')} ${filtered.length === 1 ? 'notice' : 'notices'} on the map` : `${inView.length >= 200 ? '200+' : inView.length} ${inView.length === 1 ? 'notice' : 'notices'} in view`

  const list = (
    <div className="in-view" role="list" aria-busy={loadingNow}>
      {!all.data && [0, 1, 2, 3, 4].map((k) => (
        <div key={k} aria-hidden="true" style={{ display: 'flex', gap: 12, alignItems: 'center', padding: 10 }}>
          <div className="skeleton" style={{ width: 36, height: 36, borderRadius: 12, flex: 'none' }} />
          <div style={{ flex: 1 }}><div className="skeleton" style={{ height: 16, borderRadius: 8 }} /><div className="skeleton" style={{ height: 12, width: '55%', borderRadius: 8, marginTop: 8 }} /></div>
        </div>
      ))}
      {shown.slice(0, limit).map((i) => {
        const p = present(i)
        return (
          <button key={i.id} type="button" role="listitem" className={hot === i.id ? 'hot' : ''} onClick={() => { setSelId(i.id); setSheet(false) }}
            onMouseEnter={() => setHot(i.id)} onMouseLeave={() => setHot(null)} onFocus={() => setHot(i.id)} onBlur={() => setHot(null)}>
            <TypeIcon kind={i.type} size={36} />
            <span style={{ minWidth: 0 }}><strong className="clamp" style={{ display: '-webkit-box' }}>{p.title}</strong><span className="muted small">{p.pill?.text || p.sub}</span></span>
          </button>
        )
      })}
      {shown.length > limit && (
        <button type="button" className="btn ghost small" style={{ margin: '8px 10px' }} onClick={() => setLimit((n) => n + LIST_PAGE)}>
          Show more
        </button>
      )}
      {all.done && all.data && !shown.length && <p className="muted small" style={{ padding: 10 }}>Nothing here with these filters. Zoom out, or switch on more types.</p>}
    </div>
  )

  return (
    <div className="page" style={{ minHeight: '100vh' }}>
      <div className="band" aria-hidden="true" />
      <Header />
      <main style={{ position: 'relative' }}>
        <h1 className="sr-only">Map of Northern Ireland</h1>
        <div className="map-shell">
          <div ref={el} style={{ position: 'absolute', inset: 0 }} />
          {three && <Suspense fallback={null}><Map3D items={filtered} sel={selId} onPick={setSelId} councils={lines} handle={m3} inset={inset} /></Suspense>}
          {three && <p className="map3d-tip" aria-hidden="true">Drag to move · Right-drag or Shift-drag to turn · Scroll to zoom</p>}
          {three && (
            <div className="map3d-ctl" role="group" aria-label="3D map controls">
              <button type="button" aria-label="Zoom in" onClick={() => m3.current?.zoom(1.5)}>+</button>
              <button type="button" aria-label="Zoom out" onClick={() => m3.current?.zoom(1 / 1.5)}>−</button>
              <button type="button" aria-label="Reset view" onClick={() => m3.current?.home()}>⟲</button>
            </div>
          )}
          {(loadingNow || (!three && !drawn && !!all.data?.length)) && !all.error && (
            <p className="map-loading" role="status">
              {all.loaded.size === 0 ? 'Loading notices…'
                : loadingNow ? `Loading ${ALL_TYPES.filter((t) => t !== 'policing' && !all.loaded.has(t)).map((t) => TYPE_META[t].plural.toLowerCase()).join(', ') || 'notices'}…`
                  : 'Drawing the map…'}
            </p>
          )}
          <section ref={panel} aria-label="Find notices" className={`map-panel${more ? ' open' : ''}`}>
            <div><label className="lbl" htmlFor="mq">Search the map</label>
              <input id="mq" className="input" type="search" placeholder="A town, road or topic" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <div className="show-mobile mp-bar">
              <button type="button" className="btn ghost" aria-expanded={more} aria-controls="map-filters" onClick={() => setMore(!more)}>{more ? 'Hide filters' : 'Filters'}</button>
              <button type="button" className="btn" onClick={() => setSheet(true)}>{status.replace(' on the map', '').replace(' in view', '')}: list</button>
            </div>
            <div id="map-filters" className="mp-more">
            {can3d && (
              <div role="group" aria-label="Map view" className="seg" style={{ alignSelf: 'flex-start' }}>
                {([[false, 'Flat map'], [true, '3D map']] as const).map(([v, label]) => (
                  <button key={label} type="button" aria-pressed={three === v} style={{ minHeight: 40, padding: '0 14px', fontSize: 15 }}
                    onClick={() => { setThree(v); const p = new URLSearchParams(params); if (v) p.set('view', '3d'); else p.delete('view'); setParams(p, { replace: true }) }}>{label}</button>
                ))}
              </div>
            )}
            <div role="group" aria-label="When" className="seg" style={{ alignSelf: 'flex-start' }}>
              {WHEN.map(([id, label]) => <button key={id} type="button" aria-pressed={when === id} onClick={() => setWhen(id)} style={{ minHeight: 40, padding: '0 12px', fontSize: 15 }}>{label}</button>)}
            </div>
            <div role="group" aria-label="Types" style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 6 }}>
              {available.map((t) => (
                <button key={t} type="button" className="type-toggle" aria-pressed={types.has(t)} onClick={() => toggle(t)}>
                  <TypeIcon kind={t} size={30} /><span style={{ flex: 1, minWidth: 0, lineHeight: 1.2 }}>{TYPE_META[t].plural}</span>{all.loaded.has(t) || all.done ? <span className="muted" style={{ fontSize: 13 }}>{counts[t] || 0}</span> : <span className="skeleton" aria-label="loading" style={{ width: 26, height: 12, borderRadius: 6 }} />}
                </button>
              ))}
            </div>
            <label className="check small" style={{ minHeight: 32 }}><input type="checkbox" checked={lines} onChange={(e) => setLines(e.target.checked)} />Council boundaries</label>
            </div>
            <div className="hide-mobile stack gap-8" style={{ flex: 1, minHeight: 0 }}>
              <h2 role="status" style={{ fontSize: 18 }}>{status}</h2>
              {list}
            </div>
          </section>
          {sheet && (
            <section aria-label="Notices in view" className="map-detail" style={{ zIndex: 7 }}>
              <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}><h2 role="status" style={{ fontSize: 18 }}>{status}</h2><button type="button" className="btn ghost" style={{ minHeight: 40 }} onClick={() => setSheet(false)}>Close</button></div>
              {list}
            </section>
          )}
          {sel && <Detail item={sel} onClose={() => { setSelId(null); const p = new URLSearchParams(params); p.delete('id'); setParams(p, { replace: true }) }} />}
        </div>
      </main>
    </div>
  )
}

function Detail({ item, onClose }: { item: Item; onClose: () => void }) {
  const ex = item.extra || {}
  const p = present(item)
  const when = item.type === 'consultation' || item.type === 'funding' ? (item.closes_at ? `Closes ${date(item.closes_at, { year: true })}` : 'Open now')
    : item.type === 'planning' ? `Received ${date(item.published_at, { year: true })}`
      : item.type === 'roadworks' ? dateRange(item.starts_at, item.ends_at)
        : date(item.starts_at, { weekday: true, time: true })
  return (
    <section aria-label="Details" className="map-detail">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
        <span className="row gap-12" style={{ alignItems: 'center', fontWeight: 700 }}><TypeIcon kind={item.type} size={44} />{TYPE_META[item.type].label}</span>
        <button type="button" aria-label="Close" onClick={onClose} style={{ width: 44, height: 44, borderRadius: 999, border: '1px solid var(--line)', background: '#fff', cursor: 'pointer' }}>
          <svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round"><path d="M4 4l10 10M14 4L4 14" /></svg>
        </button>
      </div>
      <h2 className="h4" style={{ overflowWrap: 'anywhere' }}>{p.title}</h2>
      <Pill pill={p.pill} />
      {item.summary && item.summary !== p.title && <p className="muted" style={{ fontSize: 17 }}>{item.summary.slice(0, 320)}{item.summary.length > 320 ? '…' : ''}</p>}
      <dl style={{ margin: 0, display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '6px 16px', fontSize: 17 }}>
        {when && <><dt className="muted">When</dt><dd style={{ margin: 0, fontWeight: 600 }}>{when}</dd></>}
        <dt className="muted">Where</dt><dd style={{ margin: 0, fontWeight: 600 }}>{ex.address || item.location?.label || item.dea || item.council?.name}</dd>
        {ex.diversion && <><dt className="muted">Diversion</dt><dd style={{ margin: 0 }}>{ex.diversion}</dd></>}
        {ex.reference && <><dt className="muted">Reference</dt><dd style={{ margin: 0 }}>{ex.reference}</dd></>}
        <dt className="muted">From</dt><dd style={{ margin: 0 }}>{item.source.name}</dd>
      </dl>
      <div className="row gap-8">
        <Link to={itemHref(item)} className="btn">Read more</Link>
        <a href={item.url} target="_blank" rel="noopener" className="btn ghost">Official page</a>
      </div>
      <Link to={`/report?item=${item.id}`} className="small">Spotted a mistake? Tell us</Link>
    </section>
  )
}
