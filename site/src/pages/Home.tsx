import { useState } from 'react'
import Contours, { contourXY } from '../components/Contours'
import { Link, useNavigate } from 'react-router-dom'
import { Page } from '../components/Layout'
import { ItemRow, RowSkeleton, TypeIcon, useAsync, useTitle } from '../components/ui'
import { LocateButton } from '../components/LocateButton'
import { POSTCODE_RE, getBoundaries, getStats, listItems, mapItems, normalisePostcode, rememberedArea } from '../lib/api'
import { TYPE_META, ago, date, present } from '../lib/format'
import type { Item, ItemType } from '../lib/types'


const TOWNS: [string, number, number][] = [
  ['Ballymena', 54.8634, -6.2768], ['Belfast', 54.597, -5.93], ['Derry~Londonderry', 54.9966, -7.3086],
  ['Newry', 54.1751, -6.3402], ['Enniskillen', 54.3438, -7.6315], ['Bangor', 54.6536, -5.6689],
]

async function happening(lat: number, lng: number): Promise<Item[]> {
  const near = [lat, lng] as [number, number]
  const [plan, roads, events, cons] = await Promise.all([
    listItems({ type: 'planning', near, radius_km: 6, sort: 'newest', limit: 2 }),
    listItems({ type: 'roadworks', near, radius_km: 15, status: 'current,upcoming', limit: 1 }),
    listItems({ type: 'event', near, radius_km: 25, status: 'upcoming,current', sort: 'soonest', limit: 1 }),
    listItems({ type: 'consultation', status: 'open', sort: 'closing', limit: 30 }),
  ])
  const c = cons.items.filter((i) => i.extra?.scope !== 'uk')
  const out = [c[0], plan.items[0], roads.items[0], events.items[0], plan.items[1], c[1]].filter(Boolean) as Item[]
  return out.slice(0, 6)
}

export default function Home() {
  useTitle('')
  const nav = useNavigate()
  const remembered = rememberedArea()
  const towns: [string, number, number][] = remembered
    ? [[remembered.place_name || remembered.council?.name || 'Your area', remembered.lat, remembered.lng], ...TOWNS.filter((t) => t[0] !== remembered.place_name).slice(0, 4)]
    : TOWNS.slice(0, 5)
  const [town, setTown] = useState(0)
  const [pc, setPc] = useState(() => rememberedArea()?.postcode || '') // last time's postcode, ready to go
  const [err, setErr] = useState('')
  const [turn, setTurn] = useState(0)
  const pick = (i: number) => { if (i !== town) { setTown(i); setTurn((t) => t + 1) } }
  const stats = useAsync(getStats, [])
  const now = useAsync(() => happening(towns[town][1], towns[town][2]), [town])
  const types = (Object.keys(TYPE_META) as ItemType[]).filter((t) => t !== 'policing' || (stats.data?.counts.policing ?? 0) > 0)

  const go = (e: React.FormEvent) => {
    e.preventDefault()
    if (!POSTCODE_RE.test(pc)) {
      setErr(pc.trim() ? 'That doesn’t look like a Northern Ireland postcode. It should start with BT, like BT42 1AA.' : 'Type your postcode first, like BT42 1AA.')
      return
    }
    nav(`/area?postcode=${encodeURIComponent(normalisePostcode(pc))}`)
  }
  const s = stats.data
  const digest = (now.data || []).slice(0, 4)

  return (
    <Page>
      <section className="section" style={{ paddingTop: 'clamp(24px, 4vw, 56px)', paddingBottom: 40 }}>
        <div className="wrap row" style={{ alignItems: 'center', gap: 24 }}>
          <div className="stack gap-24" style={{ flex: '1 1 540px', minWidth: 0, position: 'relative', zIndex: 2 }}>
            <h1 className="h-hero">Know what’s happening where you live.</h1>
            <p className="lede">Consultations, planning, roadworks, council meetings, events and funding for your part of Northern Ireland. All in one place, in plain English.</p>
            <form onSubmit={go} className="stack gap-8" style={{ maxWidth: 600 }}>
              <label htmlFor="postcode" style={{ fontWeight: 700, fontSize: 19 }}>Enter your postcode</label>
              <div className="row gap-8" style={{ padding: 10, background: '#fff', border: '1px solid var(--line-2)', borderRadius: 24, boxShadow: '0 20px 50px rgba(15,23,42,.10)' }}>
                <input id="postcode" type="text" autoComplete="postal-code" placeholder="e.g. BT42 1AA" value={pc} aria-describedby="postcode-help"
                  onChange={(e) => { setPc(e.target.value); setErr('') }}
                  style={{ flex: '1 1 200px', minWidth: 0, minHeight: 60, padding: '0 18px', border: 0, borderRadius: 16, background: 'transparent', color: 'var(--ink)', font: "600 23px var(--body)" }} />
                <button type="submit" className="btn blue" style={{ flex: '1 0 auto', minHeight: 60, fontSize: 20, padding: '0 28px' }}>Show my area</button>
              </div>
              <LocateButton onFound={(found) => { setPc(found); nav(`/area?postcode=${encodeURIComponent(found)}`) }} onError={setErr} />
              <p id="postcode-help" role="status" style={{ fontSize: 17, color: err ? '#A12A12' : 'var(--ink-3)' }}>
                {err || (remembered && pc === remembered.postcode
                  ? `Your postcode from last time${remembered.place_name ? ` (${remembered.place_name})` : ''}. Type a different one to look somewhere else.`
                  : 'No sign-up needed. We only use it to find your council and local area.')}
              </p>
            </form>
          </div>
          <div style={{ flex: '1 1 520px', minWidth: 0, position: 'relative', aspectRatio: '1000 / 780', margin: '0 -3%' }}>
            <div style={{ position: 'relative', height: '100%', aspectRatio: '1072 / 880', maxWidth: '100%', margin: '0 auto' }}>
              <Contours />
              <div role="group" aria-label="Pick a town on the map">
                {towns.map((t, i) => {
                  const [x, y] = contourXY(t[1], t[2])
                  return (
                    <button key={t[0]} type="button" className="pin" onClick={() => pick(i)} aria-pressed={i === town} aria-label={t[0]}
                      style={{ left: x + '%', top: y + '%', animationDelay: (2.4 + i * 0.18).toFixed(2) + 's' }}>
                      <span className="ring" style={{ animationDelay: (2.9 + i * 0.18).toFixed(2) + 's' }} />
                      <span className="dot" />
                      <span className="tag">{t[0]}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>
        </div>
      </section>

      <section aria-labelledby="now" className="section" style={{ paddingTop: 40, paddingBottom: 96 }}>
        <div className="wrap stack" style={{ gap: 26 }}>
          <div className="row" style={{ alignItems: 'flex-end', justifyContent: 'space-between', gap: '18px 32px' }}>
            <h2 id="now" className="h2">Happening now in {towns[town][0]}</h2>
            <div role="group" aria-label="Pick a town" className="row gap-8">
              {towns.map((t, i) => <button key={t[0]} type="button" className="chip" aria-pressed={i === town} onClick={() => pick(i)}>{t[0]}</button>)}
            </div>
          </div>
          <div className={"grid-rows " + (turn ? (turn % 2 ? "inA" : "inB") : "")}>
            {now.loading ? <RowSkeleton n={4} /> : (now.data || []).map((it) => <ItemRow key={it.id} item={it} />)}
          </div>
        </div>
      </section>

      <section aria-labelledby="track" className="section" style={{ paddingTop: 0, paddingBottom: 104 }}>
        <div className="wrap stack gap-24" style={{ paddingTop: 40, borderTop: '1px solid var(--line-2)' }}>
          <h2 id="track" style={{ fontFamily: 'var(--display)', fontWeight: 600, fontSize: 'clamp(25px, 2.5vw, 34px)', lineHeight: 1.25, letterSpacing: '-0.02em', maxWidth: '34em', textWrap: 'pretty' }}>
            {s ? <>{s.open_consultations.toLocaleString('en-GB')} open consultations and {s.planning_last_30_days.toLocaleString('en-GB')} planning applications in the last month, from {s.sources} public sources across all {s.councils} councils.{s.updated_at && <> Updated {ago(s.updated_at)}.</>}</> : 'Gathering the latest notices from across Northern Ireland…'}
          </h2>
          <nav aria-label="What we track" className="row gap-8" style={{ gap: 10 }}>
            {types.map((t) => (
              <Link key={t} to={t === 'consultation' ? '/consultations' : t === 'funding' ? '/funding' : t === 'council_meeting' ? '/councils' : `/map?types=${t}`} className="lift"
                style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 54, padding: '7px 16px 7px 8px', borderRadius: 18, background: TYPE_META[t].tint, color: 'var(--ink)', fontSize: 18, fontWeight: 700, textDecoration: 'none' }}>
                <TypeIcon kind={t} size={38} />{TYPE_META[t].short}
                {s && <span className="muted" style={{ fontWeight: 600, fontSize: 15 }}>{s.counts[t].toLocaleString('en-GB')}</span>}
              </Link>
            ))}
          </nav>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 104 }}>
        <div className="wrap row" style={{ alignItems: 'center', gap: '56px 88px' }}>
          <div className="stack" style={{ flex: '1 1 420px', gap: 36 }}>
            <h2 className="h2">One simple email a week. We do the searching.</h2>
            <ol style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 28 }}>
              {[['#2257D6', 'We gather', 'We check council and government websites every day, so you don’t have to.'],
                ['#2257D6', 'We sort', 'We match each notice to a place and a topic, and explain it in plain English.'],
                ['#2257D6', 'You get one email', 'Every Sunday, only what’s near you and what you care about.']].map(([c, h, t], i) => (
                <li key={h} style={{ display: 'flex', gap: 20 }}>
                  <span aria-hidden="true" style={{ flex: 'none', fontFamily: 'var(--display)', fontWeight: 700, fontSize: 44, lineHeight: 1, width: 40, color: c }}>{i + 1}</span>
                  <p><strong style={{ display: 'block', fontSize: 22 }}>{h}</strong>{t}</p>
                </li>
              ))}
            </ol>
            <Link to="/subscribe" className="btn round" style={{ alignSelf: 'flex-start', minHeight: 58, padding: '0 28px', fontSize: 19 }}>Get the weekly email</Link>
          </div>
          <div style={{ flex: '1 1 460px', minWidth: 0, display: 'flex', justifyContent: 'center', padding: 'clamp(18px, 3vw, 48px)', borderRadius: 40, background: '#D9E5FC' }}>
            <article aria-label="Preview of the weekly email" style={{ width: '100%', maxWidth: 480, background: '#fff', borderRadius: 20, boxShadow: '0 30px 70px rgba(27,69,173,.20)', overflow: 'hidden' }}>
              <div style={{ padding: '24px 26px', background: 'var(--blue)', color: '#fff' }}>
                <p style={{ fontSize: 16 }}>{date(nextSunday(), { weekday: true })}</p>
                <p style={{ marginTop: 4, fontFamily: 'var(--display)', fontWeight: 600, fontSize: 26, lineHeight: 1.2, letterSpacing: '-0.02em' }}>Here’s your weekly Cervitas summary for {towns[town][0]}</p>
              </div>
              <div style={{ padding: '8px 26px 24px' }}>
                {digest.map((d) => {
                  const p = present(d)
                  return (
                    <div key={d.id} style={{ display: 'flex', gap: 14, padding: '16px 0', borderBottom: '1px solid #E9ECE8' }}>
                      <TypeIcon kind={d.type} size={40} />
                      <p style={{ fontSize: 17, lineHeight: 1.4, minWidth: 0 }}><strong className="clamp" style={{ display: '-webkit-box' }}>{p.title}</strong><span className="muted">{p.pill?.text || p.sub}</span></p>
                    </div>
                  )
                })}
                <span style={{ display: 'flex', flexWrap: 'wrap', gap: '0 20px' }}>
                  <Link to="/subscribe" style={{ display: 'inline-flex', alignItems: 'center', minHeight: 48, paddingTop: 8, fontWeight: 700 }}>Get it for your postcode</Link>
                  <Link to="/email" style={{ display: 'inline-flex', alignItems: 'center', minHeight: 48, paddingTop: 8, fontWeight: 700 }}>See a full example</Link>
                </span>
              </div>
            </article>
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 104 }}>
        <div className="wrap" style={{ position: 'relative', minHeight: 'clamp(480px, calc(900px - 28vw), 760px)', borderRadius: 40, overflow: 'hidden', background: 'linear-gradient(135deg,#DCE8EE,#E7E1FA 55%,#FCE5DD)' }}>
          <MapTeaser />
          <div className="stack gap-16" style={{ position: 'relative', maxWidth: 440, margin: 'clamp(16px, 3vw, 40px)', padding: 32, borderRadius: 28, background: '#fff', boxShadow: '0 24px 60px rgba(15,23,42,.14)' }}>
            <h2 style={{ fontFamily: 'var(--display)', fontWeight: 700, fontSize: 40, lineHeight: 1.05, letterSpacing: '-0.03em' }}>Look around the whole of Northern Ireland</h2>
            <p style={{ color: 'var(--ink-2)' }}>Checking on family in Newry, or a road closure in Derry? Browse any place, not just your own.</p>
            <Link to="/map" className="btn round" style={{ alignSelf: 'flex-start', minHeight: 54 }}>Open the map</Link>
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 104 }}>
        <div className="wrap stack" style={{ gap: 40 }}>
          <h2 className="h2">Free for people. Fair for organisations.</h2>
          <div className="row gap-16">
            <div className="stack" style={{ flex: '1 1 380px', padding: 36, borderRadius: 28, background: '#fff', border: '1px solid var(--line)', gap: 18 }}>
              <h3 style={{ fontSize: 22 }}>For you</h3>
              <p style={{ fontFamily: 'var(--display)', fontWeight: 700, fontSize: 60, lineHeight: 1, letterSpacing: '-0.04em' }}>Free</p>
              <ul style={{ margin: 0, paddingLeft: 22, display: 'flex', flexDirection: 'column', gap: 8 }}><li>A weekly or monthly email for your postcode</li><li>Choose the topics you care about</li><li>Use every page and the map without signing in</li></ul>
              <Link to="/subscribe" className="btn blue" style={{ marginTop: 'auto', minHeight: 58, fontSize: 19 }}>Get the free email</Link>
            </div>
            <div className="stack" style={{ flex: '1 1 380px', padding: 36, borderRadius: 28, background: 'var(--ink)', color: '#fff', gap: 18 }}>
              <h3 style={{ fontSize: 22 }}>For organisations</h3>
              <p style={{ fontFamily: 'var(--display)', fontWeight: 700, fontSize: 60, lineHeight: 1, letterSpacing: '-0.04em' }}>Coming soon</p>
              <ul style={{ margin: 0, paddingLeft: 22, display: 'flex', flexDirection: 'column', gap: 8, color: '#E2E8F0' }}><li>Follow several areas at once</li><li>Saved searches, and deadlines you can export</li><li>For community groups, churches, charities and councillors’ offices</li></ul>
              <Link to="/organisations" className="btn white" style={{ marginTop: 'auto', minHeight: 58, fontSize: 19 }}>See what organisations get</Link>
            </div>
          </div>
        </div>
      </section>
    </Page>
  )
}

function nextSunday() {
  const d = new Date()
  d.setDate(d.getDate() + ((7 - d.getDay()) % 7 || 7))
  return d.toISOString()
}

/** A light, static rendering of NI with real notice dots: no map library needed on the home page. */
function MapTeaser() {
  const data = useAsync(async () => {
    const [fc, items] = await Promise.all([getBoundaries('councils'), mapItems()])
    return { fc, items }
  }, [])
  if (!data.data) return null
  const W = 1000, H = 760
  const bx = [-8.25, -5.35], by = [53.95, 55.35]
  const kx = Math.cos((54.6 * Math.PI) / 180)
  const s = Math.min(W / ((bx[1] - bx[0]) * kx), H / (by[1] - by[0])) * 0.92
  const ox = W * 0.62 - ((bx[0] + bx[1]) / 2 - bx[0]) * kx * s
  const px = (lng: number, lat: number) => [ox + (lng - bx[0]) * kx * s, H / 2 + ((by[0] + by[1]) / 2 - lat) * s]
  const path = (g: GeoJSON.Geometry) => {
    const polys = g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : []
    return polys.map((p) => p.map((r) => 'M' + r.map(([x, y]) => px(x, y).map((v) => v.toFixed(1)).join(' ')).join('L') + 'Z').join('')).join('')
  }
  const dots = data.data.items.filter((i) => i.location).filter((_, n) => n % 2 === 0)
  return (
    <svg aria-hidden="true" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid slice" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}>
      {data.data.fc.features.map((f, i) => <path key={i} d={path(f.geometry)} fill="#FFFFFF" fillOpacity={0.75} stroke="#B9C7DE" strokeWidth={1.2} />)}
      {dots.map((i) => { const [x, y] = px(i.location!.lng, i.location!.lat); return <circle key={i.id} cx={x} cy={y} r={4.2} fill={TYPE_META[i.type].bg} stroke="#fff" strokeWidth={1.4} opacity={0.9} /> })}
    </svg>
  )
}
