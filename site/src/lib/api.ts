/**
 * Data client. Two modes:
 *  - live: VITE_API_URL points at the FastAPI server (all features, including forms)
 *  - static: read the JSON export served alongside the site (GitHub Pages). Filtering,
 *    search and postcode lookup run in the browser; forms need the live API.
 */
import booleanPointInPolygon from '@turf/boolean-point-in-polygon'
import type { SourceHealth,
  Area, CouncilDetail, CouncilSummary, Correction, Item, ItemQuery, ItemType, Person, SourceInfo, Stats, Topic,
} from './types'

const API = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') || ''
declare const __BUILD_ID__: string
const DATA = `${import.meta.env.BASE_URL}data`
/** Static data URL for this build (GitHub Pages lets browsers cache files for 10 minutes). */
const versioned = (url: string) => (url.startsWith(DATA) ? `${url}${url.includes('?') ? '&' : '?'}v=${__BUILD_ID__}` : url)
export const LIVE = Boolean(API)
export const ALL_TYPES: ItemType[] = ['consultation', 'planning', 'roadworks', 'policing', 'council_meeting', 'event', 'funding']

const cache = new Map<string, Promise<any>>()
function getJSON<T>(url: string): Promise<T> {
  if (!cache.has(url)) {
    cache.set(url, fetch(versioned(url)).then((r) => {
      if (!r.ok) throw new ApiError(r.status, r.status === 404 ? 'Not found' : `Request failed (${r.status})`)
      return r.json()
    }).catch((e) => { cache.delete(url); throw e }))
  }
  return cache.get(url)!
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

async function live<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(API + path, { ...init, headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) } })
  const body = await r.json().catch(() => ({}))
  if (!r.ok) {
    const d = body?.detail
    throw new ApiError(r.status, typeof d === 'string' ? d : Array.isArray(d) ? d.map((x: any) => x.msg).join('. ') : 'Something went wrong')
  }
  return body as T
}

const qs = (o: Record<string, unknown>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, Array.isArray(v) ? v.join(',') : String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

// ------------------------------------------------------------------ geometry helpers

export function haversineKm(a: [number, number], b: [number, number]) {
  const R = 6371, toR = Math.PI / 180
  const dLat = (b[0] - a[0]) * toR, dLng = (b[1] - a[1]) * toR
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * toR) * Math.cos(b[0] * toR) * Math.sin(dLng / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(h))
}

// ------------------------------------------------------------------ items

async function staticType(t: ItemType): Promise<Item[]> {
  try { return await getJSON<Item[]>(`${DATA}/items/${t}.json`) } catch { return [] }
}

function matchesQuery(i: Item, words: string[]) {
  const hay = `${i.title} ${i.summary} ${i.location?.label || ''} ${i.extra?.address || ''} ${i.extra?.body_name || ''} ${i.source.name} ${i.council?.name || ''}`.toLowerCase()
  return words.every((w) => hay.includes(w))
}

const soonIso = (days: number) => new Date(Date.now() + days * 864e5).toISOString()

export function sortItems(items: Item[], sort: string | undefined, type?: string) {
  const s = sort || ({ consultation: 'closing', funding: 'closing', event: 'soonest', council_meeting: 'soonest', roadworks: 'soonest' } as any)[type || ''] || 'newest'
  const now = new Date().toISOString()
  const key = (i: Item) => i.published_at || i.starts_at || ''
  const out = [...items]
  if (s === 'closing') out.sort((a, b) => {
    const ao = a.closes_at && a.closes_at >= now ? 0 : 1, bo = b.closes_at && b.closes_at >= now ? 0 : 1
    return ao - bo || (a.closes_at || '9').localeCompare(b.closes_at || '9')
  })
  else if (s === 'soonest') out.sort((a, b) => {
    const ap = (a.ends_at || a.starts_at || '') < now ? 1 : 0, bp = (b.ends_at || b.starts_at || '') < now ? 1 : 0
    return ap - bp || (a.starts_at || '').localeCompare(b.starts_at || '')
  })
  else if (s === 'distance') out.sort((a, b) => Number(!!a.location?.approx) - Number(!!b.location?.approx) || (a.distance_km ?? 1e9) - (b.distance_km ?? 1e9))
  else out.sort((a, b) => key(b).localeCompare(key(a)))
  return out
}

export async function listItems(q: ItemQuery = {}): Promise<{ items: Item[]; total: number }> {
  if (LIVE) {
    return live(`/api/items${qs({ ...q, near: q.near ? q.near.join(',') : undefined })}`)
  }
  const types = (q.type ? q.type.split(',') : ALL_TYPES) as ItemType[]
  let items = (await Promise.all(types.map(staticType))).flat()
  if (q.council) items = items.filter((i) => (q.council === 'none' ? !i.council : i.council?.slug === q.council))
  if (q.topic) items = items.filter((i) => i.topics.includes(q.topic!))
  if (q.scope) items = items.filter((i) => (i.extra?.scope || 'local') === q.scope)
  if (q.q) {
    const words = q.q.toLowerCase().split(/\s+/).filter(Boolean)
    items = items.filter((i) => matchesQuery(i, words))
  }
  if (q.status) {
    const wanted = q.status.split(',')
    if (wanted.includes('closing_soon')) {
      const soon = soonIso(14)
      items = items.filter((i) => i.status === 'open' && i.closes_at && i.closes_at <= soon)
    } else items = items.filter((i) => i.status && wanted.includes(i.status))
  }
  if (q.near) {
    const r = q.radius_km ?? 10
    items = items
      .filter((i) => i.location)
      .map((i) => ({ ...i, distance_km: Math.round(haversineKm(q.near!, [i.location!.lat, i.location!.lng]) * 100) / 100 }))
      .filter((i) => i.distance_km! <= r)
  }
  items = sortItems(items, q.sort ?? (q.near && !q.sort ? 'distance' : undefined), types.length === 1 ? types[0] : undefined)
  const off = q.offset ?? 0
  return { items: items.slice(off, off + (q.limit ?? 50)), total: items.length }
}

export async function getItem(id: string): Promise<Item> {
  if (LIVE) return live(`/api/items/${encodeURIComponent(id)}`)
  return getJSON<Item>(`${DATA}/item/${encodeURIComponent(id)}.json`)
}

/** Smallest first, so the map fills in quickly: planning (by far the biggest) comes last. */
const MAP_ORDER: ItemType[] = ['roadworks', 'event', 'funding', 'council_meeting', 'policing', 'consultation', 'planning']

/**
 * Everything with a location, handed over a type at a time as each arrives (static site), or in one go
 * (live API). The static per-type files are the same ones the list pages use, so they're shared.
 */
export async function streamMapItems(onPart: (types: ItemType[], items: Item[]) => void): Promise<void> {
  if (LIVE) {
    const fc = await live<{ features: { properties: Item }[] }>('/api/map')
    onPart(MAP_ORDER, fc.features.map((f) => f.properties))
    return
  }
  await Promise.all(MAP_ORDER.map((t) => staticType(t).then((list) => onPart([t], list.filter((i) => i.location)))))
}

export async function mapItems(): Promise<Item[]> {
  const out: Item[] = []
  await streamMapItems((_, items) => { out.push(...items) })
  return out
}

// ------------------------------------------------------------------ reference data

export const getStats = () => (LIVE ? live<Stats>('/api/stats') : getJSON<Stats>(`${DATA}/stats.json`))
export const getCouncils = () => (LIVE ? live<CouncilSummary[]>('/api/councils') : getJSON<CouncilSummary[]>(`${DATA}/councils.json`))
export const getCouncil = (slug: string) =>
  LIVE ? live<CouncilDetail>(`/api/councils/${slug}`) : getJSON<CouncilDetail>(`${DATA}/councils/${slug}.json`)
/** Static site: fetch the data behind the main pages in the background, so they open with it ready. */
export function warmData() {
  if (LIVE) return
  for (const u of ['councils.json', 'topics.json', 'items/consultation.json', 'items/funding.json', 'items/roadworks.json', 'items/event.json', 'items/council_meeting.json', 'items/planning.json', 'boundaries/councils.geojson'])
    getJSON(`${DATA}/${u}`).catch(() => {})
}
export const getTopics = () => (LIVE ? live<Topic[]>('/api/topics') : getJSON<Topic[]>(`${DATA}/topics.json`))
export const getSourceHealth = () => (LIVE ? live<SourceHealth[]>('/api/health') : getJSON<SourceHealth[]>(`${DATA}/health.json`))
export const getSources = () => (LIVE ? live<SourceInfo[]>('/api/sources') : getJSON<SourceInfo[]>(`${DATA}/sources.json`))
export const getCorrections = () => (LIVE ? live<Correction[]>('/api/corrections') : getJSON<Correction[]>(`${DATA}/corrections.json`))
export const getBoundaries = (kind: 'councils' | 'deas' | 'assembly') =>
  getJSON<GeoJSON.FeatureCollection>(LIVE ? `${API}/api/boundaries/${kind}` : `${DATA}/boundaries/${kind}.geojson`)

// ------------------------------------------------------------------ postcode -> area

export const POSTCODE_RE = /^\s*bt\d{1,2}\s*\d[a-z]{2}\s*$/i
export const normalisePostcode = (pc: string) => {
  const s = pc.replace(/\s+/g, '').toUpperCase()
  return s.length > 3 ? `${s.slice(0, -3)} ${s.slice(-3)}` : s
}

function featureAt(fc: GeoJSON.FeatureCollection, lng: number, lat: number) {
  const pt: GeoJSON.Point = { type: 'Point', coordinates: [lng, lat] }
  return fc.features.find((f) => booleanPointInPolygon(pt, f as any)) || null
}

const COUNCIL_NAMES: Record<string, string> = {
  'antrim-newtownabbey': 'Antrim and Newtownabbey', 'ards-north-down': 'Ards and North Down',
  'armagh-banbridge-craigavon': 'Armagh City, Banbridge and Craigavon', belfast: 'Belfast',
  'causeway-coast-glens': 'Causeway Coast and Glens', 'derry-strabane': 'Derry City and Strabane',
  'fermanagh-omagh': 'Fermanagh and Omagh', 'lisburn-castlereagh': 'Lisburn and Castlereagh',
  'mid-east-antrim': 'Mid and East Antrim', 'mid-ulster': 'Mid Ulster', 'newry-mourne-down': 'Newry, Mourne and Down',
}
/** Each council's own "when is my bin day" page. Bin days are looked up by address on the council's
 *  site (or its app), so we link straight there rather than copy dates that can change. Checked Dec 2026. */
/** Sampled bin-collection patterns for a council (see backend/cervitas/bins.py and lib/bins.ts). */
export const getBinDays = (slug: string) =>
  LIVE ? live<import('./bins').BinData>(`/api/bins/${slug}`) : getJSON<import('./bins').BinData>(`${DATA}/bins/${slug}.json`)

export const BIN_DAY: Record<string, string> = {
  'antrim-newtownabbey': 'https://antrimandnewtownabbey.gov.uk/binchecker/',
  'ards-north-down': 'https://www.ardsandnorthdown.gov.uk/Recycle',
  'armagh-banbridge-craigavon': 'https://www.armaghbanbridgecraigavon.gov.uk/resident/when-is-my-bin-day/',
  belfast: 'https://www.belfastcity.gov.uk/bins-recycling-environment/bins-boxes-collections',
  'causeway-coast-glens': 'https://causewaycoastandglens.gov.uk/live/bins-and-recycling/bin-collections',
  'derry-strabane': 'https://recycling.derrystrabane.com/resources/collection-calendar/',
  'fermanagh-omagh': 'https://www.fermanaghomagh.com/services/environment-and-waste/waste-collection-calendar/',
  'lisburn-castlereagh': 'https://www.lisburncastlereagh.gov.uk/w/collection-days-and-holiday-information',
  'mid-east-antrim': 'https://www.midandeastantrim.gov.uk/bincollections',
  'mid-ulster': 'https://www.midulstercouncil.org/bincollectionday',
  'newry-mourne-down': 'https://www.newrymournedown.org/weekly-bin-collection-and-calendar',
}

export const councilName = (slug: string) => COUNCIL_NAMES[slug] || slug

/** Closest town or village centre, same rule as the backend's geo.nearest_place. */
function nearestPlace(places: [string, number, number, number][], lat: number, lng: number, maxKm = 6) {
  let best: string | null = null, bd = maxKm
  for (const [name, la, lo, pop] of places) {
    const d = haversineKm([lat, lng], [la, lo]) - Math.min(1.5, pop / 20000)
    if (d < bd) { bd = d; best = name }
  }
  return best
}

/** The postcode nearest the device's location, for "Use my location". Asks the browser (the person
 *  chooses whether to allow it), then asks postcodes.io, which already looks up typed postcodes. The
 *  position is rounded to about 10 m and isn't stored anywhere. */
export async function postcodeNearMe(): Promise<string> {
  if (!('geolocation' in navigator)) throw new Error('Your browser can’t share your location. Type your postcode instead.')
  const pos = await new Promise<GeolocationPosition>((ok, no) =>
    navigator.geolocation.getCurrentPosition(ok, no, { enableHighAccuracy: false, timeout: 15000, maximumAge: 10 * 60_000 }),
  ).catch((e: GeolocationPositionError) => {
    throw new Error(e.code === 1 ? 'Location is turned off for this site. Type your postcode instead.' : 'We couldn’t find where you are. Type your postcode instead.')
  })
  const lat = pos.coords.latitude.toFixed(4), lng = pos.coords.longitude.toFixed(4)
  const r = await fetch(`https://api.postcodes.io/postcodes?lon=${lng}&lat=${lat}&limit=1&radius=2000`).catch(() => null)
  const pc: string | undefined = r?.ok ? (await r.json()).result?.[0]?.postcode : undefined
  if (!pc || !/^BT/i.test(pc)) throw new Error('You don’t seem to be in Northern Ireland right now. Type your postcode instead.')
  return pc
}

export async function lookupArea(postcode: string): Promise<Area> {
  if (LIVE) return live<Area>(`/api/area${qs({ postcode })}`)
  const pc = normalisePostcode(postcode)
  const r = await fetch(`https://api.postcodes.io/postcodes/${encodeURIComponent(pc)}`)
  let res: any = r.ok ? (await r.json()).result : null
  if (!res) {
    const t = await fetch(`https://api.postcodes.io/terminated_postcodes/${encodeURIComponent(pc)}`)
    res = t.ok ? (await t.json()).result : null
    if (res) res = { ...res, postcode: pc }
  }
  if (!res || res.latitude == null) throw new ApiError(404, 'We couldn’t find that postcode. Check it and try again.')
  const lat = res.latitude as number, lng = res.longitude as number
  const [councils, deas, assembly, places, reps] = await Promise.all([
    getBoundaries('councils'), getBoundaries('deas'), getBoundaries('assembly'),
    getJSON<[string, number, number, number][]>(`${DATA}/places.json`).catch(() => []),
    getJSON<{ mps: Person[]; mlas: Person[]; councillors: Record<string, Person[]> }>(`${DATA}/reps.json`),
  ])
  const c = featureAt(councils, lng, lat)
  if (!c) throw new ApiError(422, 'That postcode doesn’t seem to be in Northern Ireland.')
  const slug = c.properties!.slug as string
  const dea = (featureAt(deas, lng, lat)?.properties?.name as string) || null
  const ac = (featureAt(assembly, lng, lat)?.properties?.name as string) || null
  const westminster = (res.parliamentary_constituency_2024 || res.parliamentary_constituency) as string | null
  const eq = (a?: string | null, b?: string | null) => !!a && !!b && a.toLowerCase() === b.toLowerCase()
  return {
    postcode: res.postcode,
    lat, lng,
    council: { slug, name: councilName(slug) },
    dea: dea ? { name: dea } : null,
    ward: res.admin_ward || null,
    constituency: westminster,
    assembly_constituency: ac,
    place_name: nearestPlace(places, lat, lng) || res.admin_ward || dea,
    representatives: [
      ...reps.mps.filter((m) => eq(m.area, westminster)),
      ...reps.mlas.filter((m) => eq(m.area, ac)),
      ...(reps.councillors[slug] || []).filter((m) => eq(m.area, dea)),
    ],
  }
}

// ------------------------------------------------------------------ remembered area

const KEY = 'cervitas.area'
export const rememberArea = (a: Area) => { try { localStorage.setItem(KEY, JSON.stringify(a)) } catch { /* private mode */ } }
export const rememberedArea = (): Area | null => {
  try { return JSON.parse(localStorage.getItem(KEY) || 'null') } catch { return null }
}

// ------------------------------------------------------------------ writes (live API only)

export const NO_API_MESSAGE = 'This is a preview of Cervitas, so this form isn’t switched on yet. It will be soon.'

function needLive() { if (!LIVE) throw new ApiError(503, NO_API_MESSAGE) }

export async function subscribe(body: {
  email: string; postcode: string; types: string[]; topics: string[]; frequency: 'weekly' | 'monthly' | 'daily'; radius_km: number; plan: 'free' | 'org' | 'supporter'
}) { needLive(); return live<{ ok: boolean; message: string; checkout_url: string | null }>('/api/subscribe', { method: 'POST', body: JSON.stringify(body) }) }

export async function confirm(token: string) { needLive(); return live<{ ok: boolean }>(`/api/confirm${qs({ token })}`) }

/** How far from your postcode emails look (street alerts: how close something must be). */
export const RADII: [number, string][] = [[0.5, 'Your street (500 m)'], [1, 'Your neighbourhood (1 km)'], [2, 'About 2 km'], [5, 'Your town (5 km)'], [10, 'Your wider area (10 km)']]
export interface Prefs { email: string; postcode: string; types: string[]; topics: string[]; frequency: 'weekly' | 'monthly' | 'daily'; radius_km: number; plan: string; active: boolean; council: string | null }
export async function getPrefs(token: string) { needLive(); return live<Prefs>(`/api/preferences${qs({ token })}`) }
export async function savePrefs(token: string, p: Partial<Prefs>) {
  needLive(); return live<Prefs>(`/api/preferences${qs({ token })}`, { method: 'PUT', body: JSON.stringify(p) })
}
export async function unsubscribe(token: string) { needLive(); return live(`/api/unsubscribe${qs({ token })}`, { method: 'POST' }) }
export async function deleteMe(token: string) { needLive(); return live(`/api/preferences${qs({ token })}`, { method: 'DELETE' }) }

export async function submitEvent(body: {
  title: string; starts_at: string; ends_at?: string | null; location: { lat: number; lng: number; label: string }
  description: string; contact_email: string; organiser: string; website?: string | null
}) { needLive(); return live<{ ok: boolean; message: string }>('/api/events', { method: 'POST', body: JSON.stringify(body) }) }

export async function report(body: { item_id?: string | null; message: string; email?: string | null }) {
  needLive(); return live<{ ok: boolean; message: string }>('/api/reports', { method: 'POST', body: JSON.stringify(body) })
}

export async function admin<T>(path: string, token: string, init?: RequestInit) {
  needLive(); return live<T>(`/api/admin${path}`, { ...init, headers: { Authorization: `Bearer ${token}` } })
}

export async function sendSample(body: { email: string; postcode: string; types?: string[]; topics?: string[] }) {
  needLive(); return live<{ ok: boolean; message: string; backend: string }>('/api/digest/sample', { method: 'POST', body: JSON.stringify(body) })
}

export const emailPreviewUrl = (council: string, postcode: string) =>
  LIVE ? `${API}/api/digest/preview${qs({ postcode })}` : versioned(`${DATA}/email/${council}.html`)
