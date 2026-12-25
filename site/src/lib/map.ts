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
  map.addSource('councils', { type: 'geojson', data: fc })
  map.addLayer({ id: 'council-fill', type: 'fill', source: 'councils', paint: { 'fill-color': '#2257D6', 'fill-opacity': 0.025 }, layout: { visibility: show } }, under)
  map.addLayer({ id: 'council-line', type: 'line', source: 'councils', paint: { 'line-color': '#2257D6', 'line-width': 1.6, 'line-opacity': 0.55, 'line-dasharray': [3, 2] }, layout: { visibility: show } }, under)
}

export function newMap(container: HTMLElement, opts: Partial<maplibregl.MapOptions> = {}) {
  const map = new maplibregl.Map({
    container, style: STYLE, bounds: NI_BOUNDS, fitBoundsOptions: { padding: 30 }, attributionControl: { compact: true },
    maxBounds: [[-11, 53], [-3.5, 56.3]], ...opts,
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

export { maplibregl }
