import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Page } from '../components/Layout'
import { LocateButton } from '../components/LocateButton'
import { ErrorBox, ItemRow, RowSkeleton, useAsync, useTitle } from '../components/ui'
import { POSTCODE_RE, getCouncils, listItems, lookupArea, normalisePostcode, rememberArea, rememberedArea } from '../lib/api'
import { calEntry, downloadIcs, googleCalUrl } from '../lib/calendar'
import { dateRange, plural } from '../lib/format'
import type { Item } from '../lib/types'

type When = 'any' | 'weekend' | 'week' | 'month'
const WHEN: [When, string][] = [['any', 'Any time'], ['weekend', 'This weekend'], ['week', 'Next 7 days'], ['month', 'Next 30 days']]
const SHOW = 30

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate())

/** [from, to) for a "when" choice. "This weekend" is the coming Saturday and Sunday (today, if it's one). */
export function windowFor(when: When, now = new Date()): [Date, Date] | null {
  const today = startOfDay(now)
  const plus = (n: number) => new Date(today.getFullYear(), today.getMonth(), today.getDate() + n)
  if (when === 'weekend') {
    const dow = today.getDay() // 0 Sunday, 6 Saturday
    const sat = dow === 0 ? plus(-1) : plus(6 - dow)
    return [dow === 0 ? today : sat, new Date(sat.getFullYear(), sat.getMonth(), sat.getDate() + 2)]
  }
  if (when === 'week') return [today, plus(7)]
  if (when === 'month') return [today, plus(30)]
  return null
}

const overlaps = (i: Item, w: [Date, Date] | null) => {
  if (!w || !i.starts_at) return true
  const s = new Date(i.starts_at), e = i.ends_at ? new Date(i.ends_at) : s
  return s < w[1] && e >= w[0]
}

const km = (a: [number, number], b: [number, number]) => {
  const r = (x: number) => (x * Math.PI) / 180
  const h = Math.sin(r(b[0] - a[0]) / 2) ** 2 + Math.cos(r(a[0])) * Math.cos(r(b[0])) * Math.sin(r(b[1] - a[1]) / 2) ** 2
  return 12742 * Math.asin(Math.sqrt(h))
}

export default function Events() {
  useTitle('What’s on')
  const remembered = rememberedArea()
  const [when, setWhen] = useState<When>('any')
  const [price, setPrice] = useState<'any' | 'free' | 'paid'>('any')
  const [council, setCouncil] = useState('')
  const [near, setNear] = useState<{ postcode: string; at: [number, number] } | null>(null)
  const [pc, setPc] = useState(remembered?.postcode || '')
  const [radius, setRadius] = useState(10)
  const [err, setErr] = useState('')
  const [shown, setShown] = useState(SHOW)
  const res = useAsync(() => listItems({ type: 'event', sort: 'soonest', limit: 3000 }), [])
  const councils = useAsync(getCouncils, [])

  const rows = useMemo(() => {
    const w = windowFor(when)
    const today = startOfDay(new Date())
    return (res.data?.items || [])
      .filter((i) => !i.starts_at || new Date(i.ends_at || i.starts_at) >= today)
      .filter((i) => overlaps(i, w))
      .filter((i) => price === 'any' || i.extra?.price === price)
      .filter((i) => !council || i.council?.slug === council)
      .map((i) => ({ i, d: near && i.location ? km(near.at, [i.location.lat, i.location.lng]) : null }))
      .filter((x) => !near || (x.d !== null && x.d <= radius))
      .sort((a, b) => (a.i.starts_at || '').localeCompare(b.i.starts_at || ''))
  }, [res.data, when, price, council, near, radius])

  async function goNear(postcode: string) {
    setErr('')
    if (!POSTCODE_RE.test(postcode)) return setErr('Please enter a Northern Ireland postcode, like BT42 1AA.')
    try {
      const a = await lookupArea(normalisePostcode(postcode)); rememberArea(a)
      setPc(a.postcode); setNear({ postcode: a.postcode, at: [a.lat, a.lng] }); setCouncil(''); setShown(SHOW)
    } catch (e) { setErr((e as Error).message) }
  }

  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 24 }}>
        <div className="wrap stack gap-24">
          <div className="stack gap-12">
            <h1 className="h1">What’s on</h1>
            <p className="lede">Events from every council, their tourism sites and the community. <Link to="/events/new">Add your event</Link>.</p>
          </div>
          <div role="group" aria-label="When" className="row gap-8">
            {WHEN.map(([id, label]) => <button key={id} type="button" className="chip" aria-pressed={when === id} onClick={() => { setWhen(id); setShown(SHOW) }}>{label}</button>)}
          </div>
          <div className="events-filters">
            <div className="field"><label htmlFor="ev-price">Price</label>
              <select id="ev-price" className="select" value={price} onChange={(e) => setPrice(e.target.value as typeof price)}>
                <option value="any">Free or paid</option><option value="free">Free</option><option value="paid">Paid</option>
              </select></div>
            <div className="field"><label htmlFor="ev-area">Area</label>
              <select id="ev-area" className="select" value={council} onChange={(e) => { setCouncil(e.target.value); setNear(null) }}>
                <option value="">All of Northern Ireland</option>{(councils.data || []).map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
              </select></div>
            <div className="field"><label htmlFor="ev-pc">Near a postcode</label>
              <div className="row gap-8" style={{ flexWrap: 'nowrap' }}>
                <input id="ev-pc" className="input" style={{ minHeight: 50, flex: 1, minWidth: 0 }} placeholder="e.g. BT42 1AA" value={pc} onChange={(e) => setPc(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && goNear(pc)} />
                <button type="button" className="btn" style={{ minHeight: 50 }} onClick={() => goNear(pc)}>Go</button>
              </div>
              <LocateButton onFound={(p) => goNear(p)} onError={setErr} />
            </div>
            {near && (
              <div className="field"><label htmlFor="ev-r">Within</label>
                <select id="ev-r" className="select" value={radius} onChange={(e) => setRadius(+e.target.value)}>
                  {[5, 10, 25, 50].map((r) => <option key={r} value={r}>{r} km of {near.postcode}</option>)}
                </select></div>
            )}
          </div>
          {err && <p role="alert" className="err">{err}</p>}
        </div>
      </section>
      <section aria-label="Events" className="section" style={{ paddingTop: 0, paddingBottom: 72 }}>
        <div className="wrap stack gap-12">
          <p role="status" style={{ fontWeight: 700, fontSize: 20 }}>
            {res.loading ? 'Loading…' : `${plural(rows.length, 'event')}${near ? ` within ${radius} km of ${near.postcode}` : ''}`}
            {near && <button type="button" className="btn ghost small" style={{ marginLeft: 12 }} onClick={() => setNear(null)}>Show everywhere</button>}
          </p>
          {res.error && <ErrorBox error={res.error} />}
          {res.loading && <RowSkeleton n={5} />}
          {rows.slice(0, shown).map(({ i, d }) => <EventRow key={i.id} item={i} km={d} />)}
          {rows.length > shown && <button type="button" className="btn ghost" style={{ alignSelf: 'flex-start' }} onClick={() => setShown(shown + SHOW)}>Show more ({rows.length - shown} left)</button>}
          {!res.loading && !rows.length && (
            <div className="empty"><h2 className="h4">Nothing matches</h2><p className="muted">Try “Any time”, a bigger distance, or “Free or paid”. Most listings don’t say whether they’re free.</p></div>
          )}
        </div>
      </section>
    </Page>
  )
}

function EventRow({ item, km: dist }: { item: Item; km: number | null }) {
  const cal = calEntry(item)
  const where = item.extra?.venue || item.location?.label
  const sub = [dateRange(item.starts_at, item.ends_at), where, dist !== null ? `${dist < 1 ? '<1' : Math.round(dist)} km away` : null,
    item.extra?.price === 'free' ? 'Free' : null].filter(Boolean).join(' · ')
  return (
    <div className="event-row">
      <ItemRow item={item} sub={sub} />
      {cal && (
        <div className="event-cal">
          <button type="button" className="btn ghost small" onClick={() => downloadIcs(item, cal)}>Add to calendar<span className="sr-only">: {item.title}</span></button>
          <a className="btn ghost small" href={googleCalUrl(cal)} target="_blank" rel="noopener">Google Calendar<span className="sr-only">: {item.title}</span></a>
        </div>
      )}
    </div>
  )
}
