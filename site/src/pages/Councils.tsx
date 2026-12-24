import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { arrivedByTransition, transitionClick } from '../lib/transition'
import { Page } from '../components/Layout'
import { Avatar, ErrorBox, ItemRow, SectionHead, useAsync, useTitle } from '../components/ui'
import { BIN_DAY, councilName, getBoundaries, getCouncil, getCouncils, rememberedArea } from '../lib/api'
import { date, plural } from '../lib/format'
import type { Item, ItemType, Person } from '../lib/types'

// The design's council colours (alphabetical order); your own council is shown in blue.
const COUNT_WORDS: Record<ItemType, [string, string]> = {
  consultation: ['consultation', 'consultations'], planning: ['planning application', 'planning applications'], roadworks: ['roadworks notice', 'roadworks notices'],
  policing: ['police notice', 'police notices'], council_meeting: ['council meeting', 'council meetings'], event: ['event', 'events'], funding: ['fund', 'funds'],
}

const FILLS = ['#C9DBFA', '#DAD2F6', '#DAD2F6', '#D3E9F7', '#BFE6E6', '#DAD2F6', '#C9DBFA', '#BFE6E6', '#C9DBFA', '#D3E9F7', '#C9DBFA']

/** Council shapes in the home page contour map's coordinates (viewBox 420 60 1050 880). */
type Shape = { slug: string; name: string; d: string }
let shapeCache: Shape[] | null = null
function useCouncilShapes() {
  // Cached for the session, so a page we animate into can draw its map straight away.
  const [shapes, setShapes] = useState<Shape[] | null>(shapeCache)
  useEffect(() => {
    if (shapes) return
    let alive = true
    getBoundaries('councils').then((fc) => {
      const px = (lng: number, lat: number) => `${((lng + 8.18) * 370.3 + 430).toFixed(1)} ${((55.31 - lat) * 640 + 85).toFixed(1)}`
      shapeCache = fc.features
        .map((f) => {
          const g = f.geometry as GeoJSON.Polygon | GeoJSON.MultiPolygon
          const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates
          return { slug: f.properties!.slug as string, name: f.properties!.name as string, d: polys.map((p) => p.map((r) => 'M' + r.map(([x, y]) => px(x, y)).join('L') + 'Z').join('')).join('') }
        })
        .sort((a, b) => a.name.localeCompare(b.name))
      if (alive) setShapes(shapeCache)
    }).catch(() => {})
    return () => { alive = false }
  }, [shapes])
  return shapes
}

/** NI split into its councils. `focus` lifts one council out; links go to each council's page. */
function CouncilMap({ focus, mine, small }: { focus?: string; mine?: string | null; small?: boolean }) {
  const shapes = useCouncilShapes()
  const nav = useNavigate()
  const here = useLocation().pathname
  // Arriving by an animated page change, the map has just flown in: don't drop the pieces in again.
  const [settled] = useState(arrivedByTransition)
  if (!shapes) return <div className="vt-map" style={{ aspectRatio: '1050 / 880' }} />
  return (
    <svg viewBox="420 60 1050 880" role="img" aria-label="Map of Northern Ireland’s 11 councils" className={`vt-map${settled ? ' settled' : ''}`} data-vt-ready={here}
      style={{ display: 'block', width: '100%', height: 'auto', overflow: 'visible' }}>
      {shapes.map((c, i) => {
        const on = focus ? c.slug === focus : c.slug === mine
        const fill = focus ? (on ? '#2257D6' : '#E3E8F0') : on ? '#2257D6' : FILLS[i % FILLS.length]
        const to = focus && on ? '/councils' : `/councils/${c.slug}`
        return (
          <Link key={c.slug} to={to} onClick={transitionClick(nav, to)} className={`kc k${i + 1}${focus && on ? ' lifted' : ''}`} aria-label={focus && on ? 'All councils' : c.name}>
            <path className="cc" d={c.d} fill={fill} style={small ? { strokeWidth: 3 } : undefined}><title>{c.name}</title></path>
          </Link>
        )
      })}
    </svg>
  )
}

export function Councils() {
  useTitle('Councils')
  const cs = useAsync(getCouncils, [])
  const mine = rememberedArea()?.council?.slug ?? null
  const nav = useNavigate()
  const rows = [...(cs.data || [])].sort((a, b) => a.name.localeCompare(b.name))
  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 104 }}>
        <div className="wrap stack" style={{ gap: 36 }}>
          <div className="stack gap-12">
            <h1 className="h1">Find your council</h1>
            <p className="lede" style={{ maxWidth: '40em' }}>Northern Ireland has 11 councils. Pick yours to see its meetings, councillors and local notices.</p>
          </div>
          {cs.error && <ErrorBox error={cs.error} />}
          <div className="row" style={{ alignItems: 'center', gap: '32px 72px' }}>
            <div style={{ flex: '1 1 560px', minWidth: 0 }}><CouncilMap mine={mine} /></div>
            <nav aria-label="Councils" style={{ flex: '1 1 420px', minWidth: 0, display: 'flex', flexDirection: 'column' }}>
              {rows.map((c, i) => {
                const n = Object.values(c.item_counts).reduce((a, b) => a + b, 0)
                return (
                  <Link key={c.slug} to={`/councils/${c.slug}`} onClick={transitionClick(nav, `/councils/${c.slug}`)} className={`crow r${i + 1}`} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, minHeight: 60, padding: '8px 4px', borderBottom: '1px solid #D5DAD6', color: '#0F172A', textDecoration: 'none', animationDelay: `${0.15 + i * 0.04}s` }}>
                    <strong style={{ fontSize: 20 }}>{c.name}{c.slug === mine && <span className="pill" style={{ marginLeft: 10, background: '#E3ECFD', color: '#1B45AD', fontSize: 14, verticalAlign: 'middle' }}>Yours</span>}</strong>
                    <span style={{ color: '#475569', whiteSpace: 'nowrap' }}>{plural(n, 'notice')}</span>
                  </Link>
                )
              })}
              {!cs.data && !cs.error && Array.from({ length: 11 }, (_, i) => <div key={i} className="skeleton" style={{ height: 52, margin: '4px 0' }} />)}
            </nav>
          </div>
        </div>
      </section>
    </Page>
  )
}

function MeetingTable({ rows, past }: { rows: Item[]; past?: boolean }) {
  if (!rows.length) return <p className="muted">{past ? 'No recent meetings listed.' : 'No upcoming meetings listed yet. Councils often publish dates a week or two ahead.'}</p>
  return (
    <div className="tbl-wrap"><table className="tbl tbl-stack">
      <thead><tr><th scope="col">Meeting</th><th scope="col">When</th><th scope="col">Papers</th></tr></thead>
      <tbody>{rows.map((m) => {
        const ex = m.extra || {}
        const docs = [['Agenda', ex.agenda_url], ['Minutes', ex.minutes_url], ['Audio', ex.audio_url]].filter(([, u]) => u) as [string, string][]
        return (
          <tr key={m.id}>
            <th scope="row" style={{ fontWeight: 600 }}><Link to={`/item/${m.id}`}>{m.title.replace(/ meeting$/i, '')}</Link></th>
            <td style={{ whiteSpace: 'nowrap' }}>{date(m.starts_at, { weekday: true, time: true })}</td>
            <td>{docs.length ? docs.map(([l, u], k) => <span key={l}>{k > 0 && ' · '}<a href={u} target="_blank" rel="noopener">{l}</a></span>) : <a href={m.url} target="_blank" rel="noopener">Council page</a>}</td>
          </tr>
        )
      })}</tbody>
    </table></div>
  )
}

export function Council() {
  const { slug = '' } = useParams()
  const c = useAsync(() => getCouncil(slug), [slug])
  const nav = useNavigate()
  useTitle(c.data?.name || 'Council')
  const byDea = useMemo(() => {
    const m = new Map<string, Person[]>()
    for (const p of c.data?.councillors || []) { const k = p.area || 'Other'; m.set(k, [...(m.get(k) || []), p]) }
    return m
  }, [c.data])
  if (c.error) return <Page><section className="section"><div className="wrap narrow"><ErrorBox error={c.error} /></div></section></Page>
  const d = c.data
  const hero = (
    <>
      <Link to="/councils" onClick={transitionClick(nav, '/councils')} style={{ fontWeight: 700, minHeight: 44, display: 'flex', alignItems: 'center' }}>← All councils</Link>
      <h1 className="h1">{d?.name || councilName(slug)}</h1>
    </>
  )
  const mini = <div className="council-mini" style={{ flex: '0 1 340px', minWidth: 220 }}><CouncilMap focus={slug} small /></div>
  return (
    <Page>
      {!d ? (
        <section className="section" style={{ paddingTop: 24, paddingBottom: 40 }}>
          <div className="wrap row" style={{ alignItems: 'center', gap: '24px 56px' }}>
            <div className="stack gap-16" style={{ flex: '1 1 560px', minWidth: 0 }}>{hero}<div className="skeleton" style={{ height: 120 }} /></div>
            {mini}
          </div>
        </section>
      ) : (
        <>
          <section className="section" style={{ paddingTop: 24, paddingBottom: 40 }}>
            <div className="wrap row" style={{ alignItems: 'center', gap: '24px 56px' }}>
            <div className="stack gap-16" style={{ flex: '1 1 560px', minWidth: 0 }}>
              {hero}
              <p className="lede">{d.official_name}. Split into {d.deas.length} voting areas: {d.deas.join(', ')}.</p>
              <div className="row gap-12">
                <a href={d.website} target="_blank" rel="noopener" className="btn">Go to the council’s website</a>
                {BIN_DAY[slug] && <a href={BIN_DAY[slug]} target="_blank" rel="noopener" className="btn ghost">Find your bin day</a>}
                <Link to="/subscribe" className="btn ghost">Get its news by email</Link>
              </div>
              <div className="row gap-8" style={{ marginTop: 8 }}>
                {Object.entries(d.item_counts).filter(([, n]) => n > 0).map(([t, n]) => <span key={t} className="pill" style={{ background: '#fff', border: '1px solid var(--line)' }}>{plural(n, ...COUNT_WORDS[t as ItemType])}</span>)}
              </div>
            </div>
            {mini}
            </div>
          </section>
          <section className="section" style={{ paddingTop: 0 }}>
            <div className="wrap stack" style={{ gap: 48 }}>
              <div className="stack gap-12"><h2 className="h3">Coming up</h2><p className="muted">Most meetings are open to the public. You don’t need to book.</p><MeetingTable rows={d.meetings.upcoming.slice(0, 12)} /></div>
              <div className="stack gap-12"><h2 className="h3">Already happened</h2><MeetingTable rows={d.meetings.recent.slice(0, 10)} past /></div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(480px, 100%), 1fr))', gap: '48px 40px' }}>
                {[['Have your say', d.consultations, '/consultations'], ['Planning', d.planning, `/map?types=planning`], ['Roadworks', d.roadworks, '/map?types=roadworks'], ['Events', d.events, '/map?types=event']]
                  .filter(([, rows]) => (rows as Item[]).length > 0).map(([t, rows, href]) => (
                    <section key={t as string} className="stack gap-12"><SectionHead title={t as string} href={href as string} />{(rows as Item[]).slice(0, 4).map((i) => <ItemRow key={i.id} item={i} />)}</section>
                  ))}
              </div>
              <div className="stack gap-16">
                <h2 className="h3">Councillors by area</h2>
                {byDea.size ? (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(380px, 100%), 1fr))', gap: 16 }}>
                    {[...byDea.entries()].sort().map(([dea, ps]) => (
                      <details key={dea} className="card" style={{ padding: 20 }} open={byDea.size <= 3}>
                        <summary style={{ fontWeight: 700, fontSize: 19, cursor: 'pointer', minHeight: 36 }}>{dea} ({ps.length} councillors)</summary>
                        <div className="stack gap-8" style={{ marginTop: 12 }}>
                          {ps.map((p) => <a key={p.name} href={p.url || '#'} target="_blank" rel="noopener" className="row gap-12" style={{ alignItems: 'center', color: 'var(--ink)', textDecoration: 'none' }}>
                            <Avatar initials={p.initials} colour={p.party_colour} photo={p.photo_url} size={44} /><span><strong>{p.name}</strong><br /><span className="muted small">{p.party}</span></span></a>)}
                        </div>
                      </details>
                    ))}
                  </div>
                ) : <p className="muted">We don’t list {d.name}’s councillors yet. <a href={d.website} target="_blank" rel="noopener">The council’s website</a> has them, by area.</p>}
              </div>
            </div>
          </section>
        </>
      )}
    </Page>
  )
}
