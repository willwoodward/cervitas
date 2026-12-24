import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Page } from '../components/Layout'
import { useAsync, useTitle } from '../components/ui'
import { LIVE, admin, councilName, getCorrections, getSources, listItems } from '../lib/api'
import { TYPE_META, ago, closesPill, date, itemHref } from '../lib/format'
import type { Item } from '../lib/types'

export function About() {
  useTitle('About and our sources')
  const src = useAsync(getSources, [])
  const groups = useMemo(() => {
    const m = new Map<string, typeof src.data>()
    for (const s of src.data || []) m.set(s.type, [...(m.get(s.type) || []), s])
    return [...m.entries()]
  }, [src.data])
  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 104 }}>
        <div className="wrap stack" style={{ gap: 48 }}>
          <div className="stack gap-16" style={{ maxWidth: 820 }}>
            <h1 className="h1">What is there to lose in helping others?</h1>
            <p className="lede">Public bodies publish a lot: consultations, planning notices, road closures, council papers. But it’s spread over dozens of websites, and much of it is hard to read. Most people only hear about a decision once it has been made.</p>
            <p style={{ fontSize: 20 }}>Cervitas NI gathers it in one place, sorts it by where you live and explains it in plain English. We don’t take sides. We always link to the official page, so you can check for yourself.</p>
            <p>We only read public pages, we follow each website’s rules for automated visitors (robots.txt), and we visit slowly so we never get in the way.</p>
          </div>
          <div className="stack gap-16">
            <div><h2 className="h3">Where our information comes from</h2><p className="muted" style={{ marginTop: 6 }}>Every source we check, and when we last checked it.</p></div>
            {groups.map(([type, list]) => (
              <div key={type} className="stack gap-8">
                <h3 style={{ fontSize: 19 }}>{TYPE_META[type as keyof typeof TYPE_META]?.plural || type}</h3>
                <div className="tbl-wrap"><table className="tbl">
                  <thead><tr><th scope="col">Source</th><th scope="col">Last checked</th><th scope="col">Notices</th></tr></thead>
                  <tbody>{list!.map((s) => (
                    <tr key={s.id}><th scope="row" style={{ fontWeight: 600 }}><a href={s.url} target="_blank" rel="noopener">{s.name}</a></th>
                      <td>{s.last_run_at ? ago(s.last_run_at) : 'Not yet'}{s.last_ok === false && <span className="err small"> · having trouble</span>}</td><td>{s.item_count ?? 0}</td></tr>
                  ))}</tbody>
                </table></div>
              </div>
            ))}
          </div>
          <p>Something wrong? <Link to="/report">Report a problem</Link> or see our <Link to="/corrections">corrections</Link>.</p>
        </div>
      </section>
    </Page>
  )
}

export function Corrections() {
  useTitle('Corrections')
  const c = useAsync(getCorrections, [])
  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 104 }}>
        <div className="wrap stack gap-24" style={{ maxWidth: 820 }}>
          <div className="stack gap-12"><h1 className="h1">Corrections</h1><p className="lede">When we get something wrong, we fix it and say so here. <Link to="/report">Report a problem</Link></p></div>
          {c.data && !c.data.length && <div className="empty"><p>No corrections yet. If you spot something, please tell us.</p></div>}
          {(c.data || []).map((x) => (
            <article key={x.id} className="card stack gap-8">
              <p className="muted small">{date(x.resolved_at, { year: true })}</p>
              <h2 className="h4">{x.item_id ? <Link to={`/item/${x.item_id}`}>{x.title || 'A notice'}</Link> : x.title || 'General'}</h2>
              <p>{x.public_note}</p>
            </article>
          ))}
        </div>
      </section>
    </Page>
  )
}

// ------------------------------------------------------------------ organisations workspace (in the browser)

const FOLLOW_KEY = 'cervitas.org.follow'
const COUNCILS = ['antrim-newtownabbey', 'ards-north-down', 'armagh-banbridge-craigavon', 'belfast', 'causeway-coast-glens', 'derry-strabane', 'fermanagh-omagh', 'lisburn-castlereagh', 'mid-east-antrim', 'mid-ulster', 'newry-mourne-down']

function download(name: string, text: string, type: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([text], { type }))
  a.download = name
  a.click()
}

export function Organisations() {
  useTitle('For organisations')
  const [follow, setFollow] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(FOLLOW_KEY) || '[]') } catch { return [] } })
  const [show, setShow] = useState<'all' | 'consultation' | 'funding'>('all')
  const [q, setQ] = useState('')
  const save = (f: string[]) => { setFollow(f); localStorage.setItem(FOLLOW_KEY, JSON.stringify(f)) }
  const res = useAsync(async () => (await listItems({ type: 'consultation,funding', status: 'open', sort: 'closing', limit: 5000 })).items, [])
  const rows = useMemo(() => (res.data || []).filter((i) =>
    i.closes_at && i.extra?.scope !== 'uk' && i.extra?.kind !== 'portal' && (show === 'all' || i.type === show)
    && (!follow.length || !i.council || follow.includes(i.council.slug))
    && (!q || `${i.title} ${i.summary}`.toLowerCase().includes(q.toLowerCase()))), [res.data, show, follow, q])
  const csv = () => download('cervitas-deadlines.csv', ['Closes,Type,Title,Who,Area,Link', ...rows.map((i) => [i.closes_at!.slice(0, 10), TYPE_META[i.type].label, i.title, i.extra?.body_name || i.extra?.funder || i.source.name, i.council?.name || 'All of NI', i.url].map((v) => `"${String(v).replace(/"/g, '""')}"`).join(','))].join('\n'), 'text/csv')
  const cal = () => {
    const d = (s: string) => s.slice(0, 10).replace(/-/g, '')
    download('cervitas-deadlines.ics', ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Cervitas NI//EN', ...rows.flatMap((i) => ['BEGIN:VEVENT', `UID:${i.id}@cervitasni`, `DTSTAMP:${d(new Date().toISOString())}T000000Z`, `DTSTART;VALUE=DATE:${d(i.closes_at!)}`, `SUMMARY:Closes: ${i.title.replace(/[,;\n]/g, ' ')}`, `URL:${i.url}`, 'END:VEVENT']), 'END:VCALENDAR'].join('\r\n'), 'text/calendar')
  }
  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 104 }}>
        <div className="wrap stack gap-24">
          <div className="stack gap-12" style={{ maxWidth: 820 }}>
            <h1 className="h1">Every deadline for the areas you work in</h1>
            <p className="lede">For community groups, churches, charities and councillors’ offices. Follow your areas, then download the deadlines as a spreadsheet or straight into your calendar. Team accounts with a shared weekly email are coming soon.</p>
          </div>
          <div className="card stack gap-12">
            <h2 className="h4">Areas you follow</h2>
            <div className="row gap-8">{COUNCILS.map((c) => <button key={c} type="button" className="chip" aria-pressed={follow.includes(c)} onClick={() => save(follow.includes(c) ? follow.filter((x) => x !== c) : [...follow, c])}>{councilName(c)}</button>)}</div>
            <p className="muted small">{follow.length ? 'Showing NI-wide items plus your areas.' : 'Pick one or more. With none picked, you see everything.'} Saved in this browser.</p>
          </div>
          <div className="row gap-12" style={{ alignItems: 'flex-end' }}>
            <div className="field" style={{ flex: '1 1 300px' }}><label htmlFor="oq">Search deadlines</label><input id="oq" className="input" type="search" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <div className="seg">{(['all', 'consultation', 'funding'] as const).map((s) => <button key={s} type="button" aria-pressed={show === s} onClick={() => setShow(s)}>{s === 'all' ? 'Everything' : s === 'consultation' ? 'Consultations' : 'Funding'}</button>)}</div>
          </div>
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <h2 role="status" style={{ fontSize: 20 }}>{rows.length} deadlines</h2>
            <div className="row gap-8"><button type="button" className="btn ghost" onClick={csv} disabled={!rows.length}>Download as a spreadsheet</button><button type="button" className="btn ghost" onClick={cal} disabled={!rows.length}>Download calendar file</button></div>
          </div>
          <div className="tbl-wrap"><table className="tbl">
            <thead><tr><th scope="col">Closes</th><th scope="col">What</th><th scope="col">Area</th></tr></thead>
            <tbody>{rows.slice(0, 300).map((i: Item) => (
              <tr key={i.id}><td style={{ whiteSpace: 'nowrap' }}><strong>{date(i.closes_at, { year: true })}</strong><br /><span className="muted small">{closesPill(i.closes_at)?.text}</span></td>
                <td><Link to={itemHref(i)} style={{ fontWeight: 600 }}>{i.title}</Link><br /><span className="muted small">{TYPE_META[i.type].label} · {i.extra?.body_name || i.extra?.funder || i.source.name}</span></td>
                <td>{i.council?.name || 'All of NI'}</td></tr>
            ))}</tbody>
          </table></div>
        </div>
      </section>
    </Page>
  )
}

// ------------------------------------------------------------------ editor

export function Admin() {
  useTitle('Editor')
  const [token, setToken] = useState(() => sessionStorage.getItem('cervitas.admin') || '')
  const [n, setN] = useState(0)
  const q = useAsync(() => (token && LIVE ? admin<any>('/queue', token) : Promise.resolve(null)), [token, n])
  const act = async (path: string, body: object) => { await admin(path, token, { method: 'POST', body: JSON.stringify(body) }); setN(n + 1) }
  if (!LIVE) return <Page><section className="section"><div className="wrap narrow"><h1 className="h1">Editor</h1><p className="lede" style={{ marginTop: 12 }}>The editor needs the live Cervitas API.</p></div></section></Page>
  if (!token || q.error) return (
    <Page><section className="section"><form className="wrap narrow stack gap-12" onSubmit={(e) => { e.preventDefault(); const t = (e.currentTarget.elements.namedItem('t') as HTMLInputElement).value; sessionStorage.setItem('cervitas.admin', t); setToken(t) }}>
      <h1 className="h1">Editor</h1>{q.error && <p className="err">{q.error.message}</p>}
      <div className="field"><label htmlFor="t">Admin token</label><input id="t" name="t" type="password" className="input" /></div><button className="btn" type="submit" style={{ alignSelf: 'flex-start' }}>Sign in</button>
    </form></section></Page>
  )
  const d = q.data
  return (
    <Page>
      <section className="section"><div className="wrap stack gap-32">
        <h1 className="h1">Editor</h1>
        {d && <>
          <div className="row gap-12">{[['Events to check', d.pending_events.length], ['Reports', d.reports.length], ['New items', d.new_items.length], ['Active subscribers', d.subscribers.active ?? 0], ['Sources with errors', d.sources.filter((s: any) => s.last_ok === false).length]].map(([k, v]) => <div key={k} className="card" style={{ flex: '1 1 180px' }}><p className="muted">{k}</p><p className="h2">{v}</p></div>)}</div>
          <section className="stack gap-12"><h2 className="h3">Events to check</h2>{d.pending_events.map((e: Item) => (
            <div key={e.id} className="card stack gap-8"><strong>{e.title}</strong><span className="muted">{date(e.starts_at, { weekday: true, time: true })} · {e.location?.label} · {e.extra?.organiser_name} ({e.extra?.contact_email})</span><p>{e.body}</p>
              <div className="row gap-8"><button className="btn blue" onClick={() => act(`/items/${e.id}`, { action: 'approve' })}>Approve</button><button className="btn ghost" onClick={() => act(`/items/${e.id}`, { action: 'hide' })}>Reject</button></div></div>))}
            {!d.pending_events.length && <p className="muted">Nothing waiting.</p>}</section>
          <section className="stack gap-12"><h2 className="h3">Reports</h2>{d.reports.map((r: any) => (
            <div key={r.id} className="card stack gap-8"><p style={{ whiteSpace: 'pre-line' }}>{r.message}</p><span className="muted small">{ago(r.created_at)}{r.item_id && <> · <Link to={`/item/${r.item_id}`}>item</Link></>}{r.email && ` · ${r.email}`}</span>
              <div className="row gap-8"><button className="btn" onClick={() => { const note = window.prompt('Public correction note (leave blank for none)') ?? ''; act(`/reports/${r.id}`, { public_note: note || null }) }}>Resolve</button></div></div>))}
            {!d.reports.length && <p className="muted">No open reports.</p>}</section>
          <section className="stack gap-12"><h2 className="h3">Newest items</h2><div className="tbl-wrap"><table className="tbl"><tbody>{d.new_items.slice(0, 60).map((i: Item & { hidden: boolean }) => (
            <tr key={i.id}><td>{TYPE_META[i.type].label}</td><td><Link to={itemHref(i)}>{i.title}</Link></td><td style={{ whiteSpace: 'nowrap' }}>
              <button className="btn ghost" style={{ minHeight: 38 }} onClick={() => act(`/items/${i.id}`, { action: 'approve' })}>OK</button>{' '}
              <button className="btn ghost" style={{ minHeight: 38 }} onClick={() => act(`/items/${i.id}`, { action: 'hide' })}>Hide</button></td></tr>))}</tbody></table></div></section>
        </>}
      </div></section>
    </Page>
  )
}

export function NotFound() {
  useTitle('Page not found')
  return <Page><section className="section" style={{ paddingBottom: 140 }}><div className="wrap narrow stack gap-16"><h1 className="h1">We couldn’t find that page</h1><p className="lede">It may have moved. Try the <Link to="/">home page</Link> or the <Link to="/map">map</Link>.</p></div></section></Page>
}
