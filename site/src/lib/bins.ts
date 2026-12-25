/** Bin days in the browser: pick the nearest sampled point and work out the next dates from its pattern.
 *  Data comes from backend/cervitas/bins.py (one file per council). */

export interface BinPattern {
  name: string
  kind: 'general' | 'recycling' | 'garden' | 'glass' | 'food' | 'all'
  colour: string
  weekday: number | null // 0 = Monday
  every: number | null // weeks
  anchor: string | null // a regular collection date (ISO)
  dates: string[] // the council's listed dates, holiday changes included
  url?: string | null // the round's own calendar, if the council publishes one
}

export interface BinData {
  council: string
  supported: boolean
  note: string | null
  patterns: BinPattern[][]
  points: [number, number, number, string][] // lat, lng, pattern index, postcode
}

export interface BinEstimate {
  bins: BinPattern[]
  postcode: string // the sampled postcode it came from
  exact: boolean // sampled at this very postcode
  sure: boolean // nearby samples agree
  km: number
}

const toRad = (d: number) => (d * Math.PI) / 180
function km(a: [number, number], b: [number, number]) {
  const dLat = toRad(b[0] - a[0]), dLng = toRad(b[1] - a[1])
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a[0])) * Math.cos(toRad(b[0])) * Math.sin(dLng / 2) ** 2
  return 12742 * Math.asin(Math.sqrt(h))
}

/** The nearest sampled point within 3 km; `sure` when the other samples within 1.5 km agree with it. */
export function estimate(data: BinData, lat: number, lng: number, postcode: string): BinEstimate | null {
  const norm = (p: string) => p.replace(/\s+/g, '').toUpperCase()
  const near = data.points.map((p) => ({ p, d: km([lat, lng], [p[0], p[1]]) })).filter((x) => x.d <= 3).sort((a, b) => a.d - b.d)
  if (!near.length) return null
  const exact = near.find((x) => norm(x.p[3]) === norm(postcode))
  const best = exact || near[0]
  const around = near.filter((x) => x.d <= Math.max(1.5, best.d * 1.5))
  return {
    bins: data.patterns[best.p[2]],
    postcode: best.p[3],
    exact: Boolean(exact),
    sure: around.every((x) => x.p[2] === best.p[2]),
    km: best.d,
  }
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
/** Monday-to-Sunday week number (the epoch was a Thursday). */
const weekOf = (d: Date) => Math.floor((Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 864e5 + 3) / 7)
const parse = (s: string) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }

/** Upcoming dates for one bin: the council's listed dates first (they include holiday changes), then the
 *  regular pattern after them. */
export function upcoming(b: BinPattern, today = new Date(), count = 3): string[] {
  const t = iso(today)
  const listed = b.dates.filter((d) => d >= t)
  const out = [...listed]
  if (b.every && b.anchor) {
    let d = parse(b.anchor)
    const last = listed.length ? listed[listed.length - 1] : t
    const step = b.every * 7
    // Move to the first regular date after both today and the last listed date.
    while (iso(d) <= last || iso(d) < t) d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + step)
    while (out.length < count) {
      // A listed holiday date replaces the regular date in the same week.
      const week = weekOf(d)
      if (!listed.some((x) => weekOf(parse(x)) === week)) out.push(iso(d))
      d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + step)
    }
  }
  return [...new Set(out)].sort().slice(0, count)
}

/** The next few collection days, each with the bins going out that day. */
export function schedule(bins: BinPattern[], today = new Date(), days = 3): { date: string; bins: BinPattern[] }[] {
  const by = new Map<string, BinPattern[]>()
  for (const b of bins) for (const d of upcoming(b, today, 3)) by.set(d, [...(by.get(d) || []), b])
  return [...by.entries()].sort(([a], [b]) => a.localeCompare(b)).slice(0, days).map(([date, bs]) => ({ date, bins: bs }))
}

export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
export const everyText = (n: number | null) => (n === 1 ? 'every week' : n === 2 ? 'every 2 weeks' : n ? `every ${n} weeks` : '')
