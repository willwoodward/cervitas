import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Page } from '../components/Layout'
import { Avatar, ErrorBox, ItemRow, RowSkeleton, SectionHead, useAsync, useTitle } from '../components/ui'
import { LocateButton } from '../components/LocateButton'
import { BIN_DAY, POSTCODE_RE, listItems, lookupArea, normalisePostcode, rememberArea, rememberedArea } from '../lib/api'
import type { Area as AreaT, Item, ItemType, Person } from '../lib/types'

// The map library is big: load it beside the page, not before it.
const MiniMap = lazy(() => import('../components/MiniMap').then((m) => ({ default: m.MiniMap })))

export default function Area() {
  const [params, setParams] = useSearchParams()
  const nav = useNavigate()
  const postcode = params.get('postcode') || rememberedArea()?.postcode || ''
  const area = useAsync(() => (postcode ? lookupArea(postcode) : Promise.reject(new Error('none'))), [postcode])
  useEffect(() => { if (area.data) rememberArea(area.data) }, [area.data])
  // Your own postcode again: draw the saved copy straight away, then swap in the fresh lookup.
  const saved = rememberedArea()
  const shown = area.data || (saved && normalisePostcode(saved.postcode || '') === normalisePostcode(postcode) ? saved : undefined)
  useTitle(shown ? `Your area: ${shown.place_name}` : 'Your area')

  if (!postcode || (area.error && area.error.message === 'none')) return <AskPostcode onDone={(pc) => setParams({ postcode: pc })} />
  return (
    <Page>
      {area.loading && !shown && (
        <section className="section" aria-busy="true" style={{ paddingTop: 24 }}>
          <div className="wrap row" style={{ gap: '32px 56px', alignItems: 'stretch' }}>
            <div className="stack gap-16" style={{ flex: '1 1 480px', minWidth: 0 }}>
              <p style={{ fontWeight: 700 }}>{normalisePostcode(postcode)}</p>
              <div className="skeleton" style={{ height: 84, maxWidth: 460 }} />
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 20 }}>
                {[0, 1, 2, 3].map((k) => <div key={k} className="skeleton" style={{ height: 64 }} />)}
              </div>
            </div>
            <div className="skeleton" style={{ flex: '1 1 420px', minHeight: 400, borderRadius: 32 }} />
          </div>
          <div className="wrap" style={{ marginTop: 48 }}><RowSkeleton n={3} /></div>
        </section>
      )}
      {area.error && !shown && <section className="section"><div className="wrap narrow stack gap-16"><ErrorBox error={area.error} /><AskPostcode inline onDone={(pc) => nav(`/area?postcode=${encodeURIComponent(pc)}`)} /></div></section>}
      {shown && <AreaBody a={shown} />}
    </Page>
  )
}

function AskPostcode({ onDone, inline }: { onDone: (pc: string) => void; inline?: boolean }) {
  const [pc, setPc] = useState('')
  const [err, setErr] = useState('')
  const form = (
    <form className="stack gap-8" style={{ maxWidth: 560 }} onSubmit={(e) => {
      e.preventDefault()
      if (!POSTCODE_RE.test(pc)) return setErr('Please enter a Northern Ireland postcode, starting with BT.')
      onDone(normalisePostcode(pc))
    }}>
      <label className="lbl" htmlFor="apc">Your postcode</label>
      <div className="row gap-8"><input id="apc" className="input" style={{ flex: '1 1 200px' }} autoComplete="postal-code" placeholder="e.g. BT42 1AA" value={pc} onChange={(e) => { setPc(e.target.value); setErr('') }} />
        <button className="btn blue" type="submit">Show my area</button></div>
      <LocateButton onFound={onDone} onError={setErr} />
      {err && <p className="err" role="alert">{err}</p>}
    </form>
  )
  if (inline) return form
  return (
    <Page>
      <section className="section" style={{ paddingTop: 48, paddingBottom: 120 }}>
        <div className="wrap stack gap-24 narrow">
          <h1 className="h1">Your area</h1>
          <p className="lede">Enter your postcode to see your council, your representatives and what’s happening near you.</p>
          {form}
        </div>
      </section>
    </Page>
  )
}

const RADII = [1, 5, 10, 20]

function groupReps(reps: Person[]) {
  const mps = reps.filter((r) => r.role === 'MP'), mlas = reps.filter((r) => r.role === 'MLA'), cl = reps.filter((r) => r.role === 'Councillor')
  return [
    { label: 'Your MP, at Westminster', people: mps },
    { label: `Your ${mlas.length || 5} MLAs, at Stormont`, people: mlas },
    { label: cl.length ? `Your ${cl.length} councillors` : 'Your councillors', people: cl },
  ]
}

function AreaBody({ a }: { a: AreaT }) {
  const [km, setKm] = useState(5)
  const near: [number, number] = [a.lat, a.lng]
  const slug = a.council?.slug
  const sec = useAsync(async () => {
    const [cons, roads, events, meets, fund] = await Promise.all([
      listItems({ type: 'consultation', status: 'open', sort: 'closing', limit: 200 }),
      listItems({ type: 'roadworks', near, radius_km: 12, status: 'current,upcoming', limit: 4 }),
      listItems({ type: 'event', near, radius_km: 20, status: 'upcoming,current', sort: 'soonest', limit: 4 }),
      listItems({ type: 'council_meeting', council: slug, status: 'upcoming', sort: 'soonest', limit: 3 }),
      listItems({ type: 'funding', status: 'open', sort: 'closing', limit: 200 }),
    ])
    const consult = cons.items.filter((c) => c.extra?.scope !== 'uk' && (!c.council || c.council.slug === slug))
    consult.sort((x, y) => Number(y.council?.slug === slug) - Number(x.council?.slug === slug))
    const funding = fund.items.filter((f) => f.extra?.kind !== 'portal' && (!f.council || f.council.slug === slug))
    return { consult: consult.slice(0, 3), consultTotal: consult.length, roads: roads.items, events: events.items, meets: meets.items, funding: funding.slice(0, 3), fundTotal: funding.length }
  }, [a.postcode])
  const planning = useAsync(() => listItems({ type: 'planning', near, radius_km: km, sort: 'distance', limit: 5 }), [a.postcode, km])
  const mapPins = useAsync(() => listItems({ near, radius_km: 3, limit: 40 }), [a.postcode])

  return (
    <>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 48 }}>
        <div className="wrap row" style={{ alignItems: 'stretch', gap: '32px 56px' }}>
          <div className="stack" style={{ flex: '1 1 520px', minWidth: 0, justifyContent: 'center', gap: 28 }}>
            <div className="stack gap-12">
              <p style={{ fontWeight: 600 }}>{a.postcode} <Link to="/area" onClick={() => localStorage.removeItem('cervitas.area')} style={{ display: 'inline-block', padding: '10px 8px' }}>Change postcode</Link></p>
              <h1 className="h1" style={{ fontSize: 'clamp(48px, 7vw, 100px)' }}>{a.place_name}</h1>
            </div>
            <dl style={{ margin: 0, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(220px, 100%), 1fr))', gap: '20px 32px' }}>
              {[
                ['Your council', a.council ? <Link to={`/councils/${a.council.slug}`}>{a.council.name}</Link> : '—'],
                ['Your bin day', a.council && BIN_DAY[a.council.slug] ? <a href={BIN_DAY[a.council.slug]} target="_blank" rel="noopener">Check it with {a.council.name}<span className="sr-only"> (opens the council’s website)</span> ↗</a> : '—'],
                ['Your council voting area (DEA)', a.dea?.name || '—'],
                ['Your ward', a.ward || '—'],
                ['Your Assembly and Westminster area', a.assembly_constituency && a.constituency && a.assembly_constituency !== a.constituency ? `${a.assembly_constituency} (Assembly), ${a.constituency} (Westminster)` : a.constituency || a.assembly_constituency || '—'],
              ].map(([k, v]) => (
                <div key={String(k)} style={{ borderTop: '2px solid var(--ink)', paddingTop: 10 }}><dt className="muted">{k}</dt><dd style={{ margin: 0, fontWeight: 700, fontSize: 20 }}>{v}</dd></div>
              ))}
            </dl>
          </div>
          <div style={{ flex: '1 1 420px', minWidth: 0, position: 'relative', minHeight: 400, borderRadius: 32, overflow: 'hidden', border: '1px solid var(--line-2)' }}>
            <Suspense fallback={<div className="skeleton" style={{ position: 'absolute', inset: 0, borderRadius: 0 }} />}>
              <MiniMap center={[a.lng, a.lat]} dea={a.dea?.name} items={mapPins.data?.items || []} />
            </Suspense>
            <Link to={`/map?near=${a.lat},${a.lng}`} className="btn" style={{ position: 'absolute', left: 20, bottom: 20, zIndex: 3 }}>Open the map</Link>
          </div>
        </div>
      </section>

      {a.representatives.length > 0 && (
        <section aria-labelledby="reps" className="section" style={{ paddingTop: 24, paddingBottom: 64 }}>
          <div className="wrap stack" style={{ gap: 22 }}>
            <div><h2 id="reps" className="h3">Your representatives</h2><p style={{ marginTop: 8, color: 'var(--ink-2)' }}>The people elected to speak for you. You can contact any of them, whoever you voted for.</p></div>
            {groupReps(a.representatives).map((g) => (
              <div key={g.label} className="stack gap-8">
                <h3 style={{ fontSize: 18 }}>{g.label}</h3>
                {g.people.length ? (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(236px, 100%), 1fr))', gap: 12 }}>
                    {g.people.map((r) => (
                      <a key={r.name} href={r.url || '#'} target="_blank" rel="noopener" className="lift" style={{ display: 'flex', alignItems: 'center', gap: 13, padding: 13, background: '#fff', border: '1px solid #DDE1DC', borderRadius: 20, color: 'var(--ink)', textDecoration: 'none' }}>
                        <Avatar initials={r.initials} colour={r.party_colour} photo={r.photo_url} />
                        <span style={{ lineHeight: 1.3, minWidth: 0 }}><strong style={{ display: 'block', fontSize: 18 }}>{r.name}</strong><span className="muted" style={{ fontSize: 16 }}>{r.party}</span></span>
                      </a>
                    ))}
                  </div>
                ) : (
                  <p className="muted">We don’t list these yet for {a.council?.name}. {a.council && <Link to={`/councils/${a.council.slug}`}>See the council page</Link>} for how to find them.</p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="section" style={{ paddingBottom: 104 }}>
        <div className="wrap" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(520px, 100%), 1fr))', gap: '60px 40px', alignItems: 'start' }}>
          <Sec kind="consultation" label="Have your say" href="/consultations" more={sec.data ? `See all ${sec.data.consultTotal}` : 'See all'} items={sec.data?.consult} loading={sec.loading} empty="No open consultations right now." />
          <section className="stack gap-12">
            <SectionHead title="Planning near you" href={`/map?types=planning&near=${a.lat},${a.lng}`} more="See all planning" />
            <div role="group" aria-label="How far from you" className="row" style={{ alignItems: 'center', gap: '6px 14px' }}>
              <span style={{ fontWeight: 600 }}>Show plans within</span>
              <div className="seg">{RADII.map((n) => <button key={n} type="button" aria-pressed={n === km} onClick={() => setKm(n)}>{n} km</button>)}</div>
            </div>
            {planning.loading ? <RowSkeleton /> : planning.data!.items.length ? planning.data!.items.map((it) => <ItemRow key={it.id} item={it} />) : <p className="muted">No new planning applications within {km} km in the last few weeks.</p>}
            {planning.data && planning.data.total > 5 && <p className="muted small">{planning.data.total} applications within {km} km.</p>}
          </section>
          <Sec kind="roadworks" label="Roadworks" href={`/map?types=roadworks&near=${a.lat},${a.lng}`} more="See all roadworks" items={sec.data?.roads} loading={sec.loading} empty="No roadworks listed near you." />
          <Sec kind="event" label="Events" href={`/map?types=event&near=${a.lat},${a.lng}`} more="See all events" items={sec.data?.events} loading={sec.loading} empty="No events listed near you yet." />
          <Sec kind="council_meeting" label="Council meetings" href={slug ? `/councils/${slug}` : '/councils'} more="See all meetings" items={sec.data?.meets} loading={sec.loading} empty={`We don’t have upcoming meetings for ${a.council?.name} yet.`} />
          <Sec kind="funding" label="Funding you could apply for" href="/funding" more={sec.data ? `See all ${sec.data.fundTotal}` : 'See all'} items={sec.data?.funding} loading={sec.loading} empty="No funding open right now." />
          <aside className="stack gap-12">
            <div className="stack gap-16" style={{ padding: 30, borderRadius: 28, background: 'var(--blue)', color: '#fff' }}>
              <h2 className="h3">Get this every Sunday</h2>
              <p>One short email about {a.place_name}. Free, and you can stop at any time.</p>
              <Link to={`/subscribe?postcode=${encodeURIComponent(a.postcode)}`} className="btn">Sign me up</Link>
            </div>
            <p>Running a coffee morning, church event or class? <Link to="/events/new" style={{ fontWeight: 700 }}>Add it for free</Link></p>
          </aside>
        </div>
      </section>
    </>
  )
}

function Sec({ label, href, more, items, loading, empty }: { kind: ItemType; label: string; href: string; more: string; items?: Item[]; loading: boolean; empty: string }) {
  return (
    <section className="stack gap-12">
      <SectionHead title={label} href={href} more={more} />
      {loading ? <RowSkeleton /> : items && items.length ? items.map((it) => <ItemRow key={it.id} item={it} />) : <p className="muted">{empty}</p>}
    </section>
  )
}

