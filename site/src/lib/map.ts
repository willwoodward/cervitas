import * as maplibregl from 'maplibre-gl'
import type { Map as MLMap } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// MapLibre 6 finds its worker relative to its own module, which breaks once Vite bundles it.
// Let Vite build the worker (with its imports) and hand MapLibre the URL.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { getBoundaries } from './api'
import { TYPE_META } from './format'
import type { Item, ItemType } from './types'

// OpenFreeMap: free vector tiles, no key. Positron is a calm, light base for our colours.
maplibregl.setWorkerUrl(workerUrl)

export const STYLE = 'https://tiles.openfreemap.org/styles/positron'

/** Fetch the map's worker script ahead of a visit, so the map can start drawing straight away.
 *  (Our own file only: the base-map tiles come from OpenFreeMap, so they wait until you open a map.) */
export function warmMap() { fetch(workerUrl).catch(() => {}) }
export const NI_BOUNDS: [[number, number], [number, number]] = [[-8.25, 53.95], [-5.35, 55.35]]

/** Draw a TypeIcon into an ImageData for use as a map symbol. */
export function iconImage(kind: ItemType, size = 40, ring = true): ImageData {
  const ratio = 2, px = size * ratio
  const c = document.createElement('canvas')
  c.width = c.height = px
  const ctx = c.getContext('2d')!
  const t = TYPE_META[kind]
  const r = px * 0.32, pad = ring ? 3 * ratio : 0
  const rr = (x: number, y: number, w: number, h: number, rad: number) => {
    ctx.beginPath(); ctx.moveTo(x + rad, y); ctx.arcTo(x + w, y, x + w, y + h, rad); ctx.arcTo(x + w, y + h, x, y + h, rad)
    ctx.arcTo(x, y + h, x, y, rad); ctx.arcTo(x, y, x + w, y, rad); ctx.closePath()
  }
  if (ring) { ctx.fillStyle = '#fff'; rr(0, 0, px, px, r + pad / 2); ctx.fill() }
  ctx.fillStyle = t.bg
  rr(pad, pad, px - pad * 2, px - pad * 2, r)
  ctx.fill()
  const g = (px - pad * 2) * 0.54, s = g / 24
  ctx.save()
  ctx.translate(px / 2 - g / 2, px / 2 - g / 2)
  ctx.scale(s, s)
  ctx.strokeStyle = t.fg; ctx.lineWidth = 2; ctx.lineCap = 'round'; ctx.lineJoin = 'round'
  ctx.stroke(new Path2D(t.path))
  ctx.restore()
  return ctx.getImageData(0, 0, px, px)
}

export function addIcons(map: MLMap) {
  for (const k of Object.keys(TYPE_META) as ItemType[]) {
    if (!map.hasImage(`t-${k}`)) map.addImage(`t-${k}`, iconImage(k), { pixelRatio: 2 })
  }
}

export function toFC(items: Item[]): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: items.filter((i) => i.location).map((i) => ({
      type: 'Feature', id: undefined,
      geometry: { type: 'Point', coordinates: [i.location!.lng, i.location!.lat] },
      properties: { id: i.id, type: i.type, title: i.title },
    })),
  }
}

/** before: draw the lines under this layer (e.g. the notice markers), if it exists. */
export async function addCouncilLines(map: MLMap, visible: boolean | (() => boolean) = true, before?: string) {
  const fc = await getBoundaries('councils')
  if (map.getSource('councils')) return
  const show = (typeof visible === 'function' ? visible() : visible) ? 'visible' : 'none'
  const under = before && map.getLayer(before) ? before : undefined
  // promoteId lets a council be tinted by feature state: 'hover' (under the pointer) and 'mine' (your area).
  map.addSource('councils', { type: 'geojson', data: fc, promoteId: 'slug' })
  map.addLayer({ id: 'council-fill', type: 'fill', source: 'councils', layout: { visibility: show }, paint: { 'fill-color': '#2257D6',
    'fill-opacity': ['case', ['boolean', ['feature-state', 'hover'], false], 0.085, ['boolean', ['feature-state', 'mine'], false], 0.07, 0.025],
    'fill-opacity-transition': { duration: 250, delay: 0 } } }, under)
  map.addLayer({ id: 'council-line', type: 'line', source: 'councils', layout: { visibility: show }, paint: { 'line-color': '#2257D6', 'line-dasharray': [3, 2],
    'line-width': ['case', ['boolean', ['feature-state', 'mine'], false], 2.4, 1.6],
    'line-opacity': ['case', ['boolean', ['feature-state', 'mine'], false], 0.85, 0.55] } }, under)
}

// ---- base map in the site's colours: warm paper land, soft blue water, gentle greens, white roads with warm
// edges, ink labels, and the clutter (US road shields, path names, minor labels) hidden. Applied to the
// OpenFreeMap style as it loads, so there's no copy of the style to keep up to date.
const PAINT: Record<string, Record<string, unknown>> = {
  background: { 'background-color': '#F3F1EA' },
  park: { 'fill-color': '#E3ECDD' },
  landcover_wood: { 'fill-color': '#E1EADB' },
  landuse_residential: { 'fill-color': '#EEECE5' },
  water: { 'fill-color': '#CBDCF2' },
  waterway: { 'line-color': '#B9CFEE' },
  building: { 'fill-color': '#E8E5DC', 'fill-outline-color': '#DCD8CD' },
  road_area_pier: { 'fill-color': '#F3F1EA' },
  road_pier: { 'line-color': '#F3F1EA' },
  highway_path: { 'line-color': '#E9E6DD' },
  highway_minor: { 'line-color': '#FFFFFF', 'line-opacity': 1 },
  highway_major_casing: { 'line-color': '#DDD8CB' },
  highway_major_inner: { 'line-color': '#FFFFFF' },
  highway_major_subtle: { 'line-color': 'rgba(221,216,203,0.8)' },
  highway_motorway_casing: { 'line-color': '#D9CFB8' },
  highway_motorway_inner: { 'line-color': ['interpolate', ['linear'], ['zoom'], 5.8, 'rgba(217,207,184,0.6)', 6, '#FFFBF0'] },
  highway_motorway_subtle: { 'line-color': 'rgba(217,207,184,0.6)' },
  highway_motorway_bridge_casing: { 'line-color': '#D9CFB8' },
  highway_motorway_bridge_inner: { 'line-color': ['interpolate', ['linear'], ['zoom'], 5.8, 'rgba(217,207,184,0.6)', 6, '#FFFBF0'] },
  tunnel_motorway_casing: { 'line-color': '#DDD8CB' },
  tunnel_motorway_inner: { 'line-color': '#F6F3EA' },
  railway: { 'line-color': '#D8D4CA' }, railway_transit: { 'line-color': '#D8D4CA' }, railway_service: { 'line-color': '#D8D4CA' },
  railway_dashline: { 'line-color': '#F3F1EA' }, railway_transit_dashline: { 'line-color': '#F3F1EA' }, railway_service_dashline: { 'line-color': '#F3F1EA' },
  boundary_2: { 'line-color': '#B7BDC6' }, boundary_3: { 'line-color': '#C9CED5' }, boundary_disputed: { 'line-color': '#C9CED5' },
  water_name_point_label: { 'text-color': '#3D5A99', 'text-halo-color': 'rgba(243,241,234,0.85)' },
  water_name_line_label: { 'text-color': '#3D5A99', 'text-halo-color': 'rgba(243,241,234,0.85)' },
  waterway_line_label: { 'text-color': '#6C84B5', 'text-halo-color': 'rgba(243,241,234,0.85)' },
  'highway-name-minor': { 'text-color': '#64748B', 'text-halo-color': '#FFFFFF' },
  'highway-name-major': { 'text-color': '#475569', 'text-halo-color': '#FFFFFF' },
  label_other: { 'text-color': '#475569', 'text-halo-color': '#F3F1EA' },
  label_village: { 'text-color': '#334155', 'text-halo-color': '#F3F1EA' },
  label_town: { 'text-color': '#0F172A', 'text-halo-color': '#F3F1EA' },
  label_city: { 'text-color': '#0F172A', 'text-halo-color': '#F3F1EA' },
  label_city_capital: { 'text-color': '#0F172A', 'text-halo-color': '#F3F1EA' },
  label_state: { 'text-color': '#475569', 'text-halo-color': '#F3F1EA' },
}
const HIDE = new Set(['highway-shield-us-interstate', 'road_shield_us', 'highway-name-path', 'aeroway-taxiway', 'label_country_3'])

export function tintStyle(style: maplibregl.StyleSpecification): maplibregl.StyleSpecification {
  return {
    ...style,
    layers: style.layers.map((l) => {
      const paint = PAINT[l.id]
      const hidden = HIDE.has(l.id)
      if (!paint && !hidden) return l
      return {
        ...l,
        ...(paint ? { paint: { ...('paint' in l ? l.paint : {}), ...paint } } : {}),
        ...(hidden ? { layout: { ...('layout' in l ? l.layout : {}), visibility: 'none' } } : {}),
      } as maplibregl.LayerSpecification
    }),
  }
}

export function newMap(container: HTMLElement, opts: Partial<maplibregl.MapOptions> = {}) {
  const map = new maplibregl.Map({
    container, style: STYLE, bounds: NI_BOUNDS, fitBoundsOptions: { padding: 30 }, attributionControl: { compact: true },
    maxBounds: [[-11, 53], [-3.5, 56.3]], transformStyle: (_prev, next) => tintStyle(next), ...opts,
  })
  return map
}

/** The stretch of road a roadworks notice is about, picked out of the base map's own road lines.
 *  Notices give a point, the road's name ("Newry Road, WARRENPOINT – Lane closure") and DfI's road
 *  number (A0002 = the A2), so we keep road lines with that name or number close to the point.
 *  Only tiles already loaded are searched, so call it once the map has settled on the notice. */
export function roadFor(map: MLMap, it: Item, radiusM = 700): GeoJSON.FeatureCollection {
  const empty: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }
  if (it.type !== 'roadworks' || !it.location || !map.getSource('openmaptiles')) return empty
  // Compare names without spaces or punctuation, so "Meeting House Road" matches "Meetinghouse Road".
  const norm = (t: unknown) => String(t || '').toLowerCase().replace(/[^a-z0-9]/g, '')
  const name = norm(it.title.split(/,| – | - /)[0])
  const m = /^([AMB])0*(\d+)$/i.exec(String(it.extra?.road || ''))
  const ref = m ? `${m[1].toUpperCase()}${m[2]}` : null
  const { lat, lng } = it.location
  const kx = 111320 * Math.cos((lat * Math.PI) / 180), ky = 110540
  const near = (c: number[]) => Math.hypot((c[0] - lng) * kx, (c[1] - lat) * ky) < radiusM
  const lines = (g: GeoJSON.Geometry): number[][][] => g.type === 'LineString' ? [g.coordinates] : g.type === 'MultiLineString' ? g.coordinates : []
  const features: GeoJSON.Feature[] = []
  for (const f of map.querySourceFeatures('openmaptiles', { sourceLayer: 'transportation_name' })) {
    const p = f.properties || {}
    const hit = (name.length > 3 && (norm(p.name) === name || norm(p['name:latin']) === name)) || (ref && String(p.ref || '') === ref)
    if (!hit) continue
    const parts = lines(f.geometry).filter((l) => l.some(near))
    if (parts.length) features.push({ type: 'Feature', properties: {}, geometry: { type: 'MultiLineString', coordinates: parts } })
  }
  return { type: 'FeatureCollection', features }
}

// ---- relief: soft hill shading and faint contour lines (echoing the home page), from the free, keyless
// Terrain Tiles dataset on AWS Open Data (Mapzen terrarium encoding). Loaded on demand, main map only.
const DEM_URL = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'
const DEM_CREDIT = '<a href="https://registry.opendata.aws/terrain-tiles/" target="_blank" rel="noopener">Elevation: Terrain Tiles (Mapzen, AWS Open Data)</a>'
let demSource: Promise<{ shared: string; contours: string }> | null = null
function dem() {
  demSource ??= import('maplibre-contour').then(({ default: mlcontour }) => {
    const src = new mlcontour.DemSource({ url: DEM_URL, encoding: 'terrarium', maxzoom: 12, worker: true, cacheSize: 100 })
    src.setupMaplibre(maplibregl)
    return {
      shared: src.sharedDemProtocolUrl,
      contours: src.contourProtocolUrl({ thresholds: { 8: [100, 500], 10: [50, 250], 12: [25, 100], 14: [10, 50] }, elevationKey: 'ele', levelKey: 'level', contourLayer: 'contours', buffer: 1 }),
    }
  })
  return demSource
}

export async function addRelief(map: MLMap, before = 'waterway') {
  const { shared, contours } = await dem()
  if (map.getSource('dem') || !map.getStyle()) return
  const under = map.getLayer(before) ? before : undefined
  map.addSource('dem', { type: 'raster-dem', tiles: [shared], encoding: 'terrarium', tileSize: 256, maxzoom: 12, attribution: DEM_CREDIT })
  map.addLayer({ id: 'hillshade', type: 'hillshade', source: 'dem', paint: {
    'hillshade-exaggeration': ['interpolate', ['linear'], ['zoom'], 6, 0.55, 12, 0.22], 'hillshade-shadow-color': 'rgba(92,80,56,0.45)',
    'hillshade-highlight-color': 'rgba(255,255,255,0.35)', 'hillshade-accent-color': 'rgba(92,80,56,0.15)' } }, under)
  map.addSource('contours', { type: 'vector', tiles: [contours], maxzoom: 15 })
  map.addLayer({ id: 'contour-lines', type: 'line', source: 'contours', 'source-layer': 'contours', minzoom: 8,
    paint: { 'line-color': '#2257D6', 'line-opacity': ['interpolate', ['linear'], ['zoom'], 8, ['match', ['get', 'level'], 1, 0.16, 0.06], 13, ['match', ['get', 'level'], 1, 0.22, 0.1]], 'line-width': ['match', ['get', 'level'], 1, 1, 0.6] } }, under)
}

/** Councils tint and show their name under the pointer (wide screens, zoomed out), and a click on one
 *  (away from any notice) zooms smoothly to it. */
export function councilHover(map: MLMap, avoid: string[] = ['points']) {
  if (!map.getLayer('council-fill')) return () => {}
  let hovered: string | null = null
  const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: 'council-tip', offset: 14 })
  const clear = () => { if (hovered) map.setFeatureState({ source: 'councils', id: hovered }, { hover: false }); hovered = null; tip.remove() }
  const move = (e: maplibregl.MapLayerMouseEvent) => {
    const f = e.features?.[0]
    if (!f || map.getZoom() > 10 || !window.matchMedia('(hover: hover)').matches) return clear()
    const id = String(f.properties?.slug)
    if (id !== hovered) { clear(); hovered = id; map.setFeatureState({ source: 'councils', id }, { hover: true }) }
    tip.setLngLat(e.lngLat).setText(String(f.properties?.name || '')).addTo(map)
  }
  const click = (e: maplibregl.MapLayerMouseEvent) => {
    if (map.getZoom() > 10) return
    if (map.queryRenderedFeatures(e.point, { layers: avoid.filter((l) => map.getLayer(l)) }).length) return
    const f = e.features?.[0]
    if (!f) return
    const b = new maplibregl.LngLatBounds()
    const walk = (c: unknown): void => { if (Array.isArray(c) && typeof c[0] === 'number') b.extend(c as [number, number]); else if (Array.isArray(c)) c.forEach(walk) }
    walk((f.geometry as GeoJSON.Polygon | GeoJSON.MultiPolygon).coordinates)
    map.fitBounds(b, { padding: 60, duration: 900 })
  }
  map.on('mousemove', 'council-fill', move); map.on('mouseleave', 'council-fill', clear); map.on('click', 'council-fill', click)
  return () => { map.off('mousemove', 'council-fill', move); map.off('mouseleave', 'council-fill', clear); map.off('click', 'council-fill', click); clear() }
}

/** "Your area": tint your council and mark your postcode with a soft pin. */
export function markMyArea(map: MLMap, area: { lat: number; lng: number; council?: { slug: string } | null; postcode?: string }) {
  if (area.council?.slug && map.getSource('councils')) map.setFeatureState({ source: 'councils', id: area.council.slug }, { mine: true })
  const el = document.createElement('div')
  el.className = 'my-pin'
  el.setAttribute('role', 'img')
  el.setAttribute('aria-label', `Your postcode${area.postcode ? `, ${area.postcode}` : ''}`)
  el.innerHTML = '<span></span>'
  return new maplibregl.Marker({ element: el }).setLngLat([area.lng, area.lat]).addTo(map)
}

// ---- clusters as rings split by type colour (HTML markers over the cluster positions)
export const CLUSTER_TYPES: ItemType[] = ['consultation', 'planning', 'roadworks', 'event', 'council_meeting', 'funding', 'policing']
/** clusterProperties for a GeoJSON source: a running count per type inside each cluster. */
export const clusterCounts = Object.fromEntries(CLUSTER_TYPES.map((t) => [t, ['+', ['case', ['==', ['get', 'type'], t], 1, 0]]])) as Record<string, maplibregl.ExpressionSpecification>

function donut(props: Record<string, number>, onClick: () => void) {
  const total = props.point_count
  const r = total >= 200 ? 32 : total >= 50 ? 26 : total >= 10 ? 22 : 18
  const w = r * 2 + 8, c = w / 2, ring = Math.max(5, Math.round(r * 0.3)), rr = r - ring / 2
  const circ = 2 * Math.PI * rr
  let off = 0
  const segs = CLUSTER_TYPES.filter((t) => props[t] > 0).map((t) => {
    const len = (props[t] / total) * circ
    const seg = `<circle r="${rr}" cx="${c}" cy="${c}" fill="none" stroke="${TYPE_META[t].bg}" stroke-width="${ring}" stroke-dasharray="${len} ${circ - len}" stroke-dashoffset="${-off}" transform="rotate(-90 ${c} ${c})"/>`
    off += len
    return seg
  }).join('')
  const parts = CLUSTER_TYPES.filter((t) => props[t] > 0).map((t) => `${props[t]} ${TYPE_META[t].plural.toLowerCase()}`).join(', ')
  const el = document.createElement('button')
  el.type = 'button'
  el.className = 'cluster-donut'
  el.setAttribute('aria-label', `${total} notices here: ${parts}. Zoom in`)
  el.style.width = el.style.height = `${w}px`
  el.innerHTML = `<svg width="${w}" height="${w}" viewBox="0 0 ${w} ${w}" aria-hidden="true"><circle r="${r + 3}" cx="${c}" cy="${c}" fill="#fff"/>${segs}<circle r="${r - ring}" cx="${c}" cy="${c}" fill="#fff"/></svg><span style="font-size:${total >= 1000 ? 12 : total >= 100 ? 13 : 14}px">${props.point_count_abbreviated ?? total}</span>`
  el.addEventListener('click', (e) => { e.stopPropagation(); onClick() })
  return el
}

/** Keep ring markers in step with the clusters of `source`. Returns a function that removes them. */
export function clusterRings(map: MLMap, source: string, onClick: (clusterId: number, at: [number, number]) => void) {
  let shown = new Map<string, maplibregl.Marker>()
  const update = () => {
    if (!map.getSource(source) || !map.isSourceLoaded(source)) return
    const next = new Map<string, maplibregl.Marker>()
    for (const f of map.querySourceFeatures(source)) {
      const p = f.properties as Record<string, number> | null
      if (!p?.cluster) continue
      // Keyed by contents too: cluster ids are reused after the data changes (filters).
      const key = `${p.cluster_id}:${p.point_count}:${CLUSTER_TYPES.map((t) => p[t] || 0).join('.')}`
      if (next.has(key)) continue
      const at = (f.geometry as GeoJSON.Point).coordinates as [number, number]
      const m = shown.get(key) || new maplibregl.Marker({ element: donut(p, () => onClick(p.cluster_id, at)) }).setLngLat(at).addTo(map)
      next.set(key, m)
    }
    for (const [k, m] of shown) if (!next.has(k)) m.remove()
    shown = next
  }
  const onData = (e: maplibregl.MapSourceDataEvent) => { if (e.sourceId === source && e.isSourceLoaded) update() }
  // 'idle' as well: after a jump the source can finish loading without a matching event. Updating markers
  // doesn't change the map, so this can't loop.
  map.on('sourcedata', onData); map.on('move', update); map.on('moveend', update); map.on('idle', update)
  update()
  return () => { map.off('sourcedata', onData); map.off('move', update); map.off('moveend', update); map.off('idle', update); for (const m of shown.values()) m.remove(); shown = new Map() }
}

export { maplibregl }
