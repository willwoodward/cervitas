import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Page } from '../components/Layout'
import { ErrorBox, Pill, useAsync, useTitle } from '../components/ui'
import { getCouncils, listItems } from '../lib/api'
import { amount, closesPill, daysUntil, itemHref, plural } from '../lib/format'
import type { Item } from '../lib/types'

const WHO: [string, string][] = [['all', 'Show all'], ['individual', 'Just me'], ['community_group', 'Community group'], ['charity', 'Charity'], ['business', 'Business'], ['farm', 'Farm'], ['public_body', 'School or public body']]

export default function Funding() {
  useTitle('Find funding')
  const [w, setW] = useState('all')
  const [amt, setAmt] = useState(0)
  const [dl, setDl] = useState(999)
  const [ar, setAr] = useState('')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState('')
  const res = useAsync(() => listItems({ type: 'funding', status: 'open', sort: 'closing', limit: 2000 }), [])
  const councils = useAsync(getCouncils, [])
  const all = res.data?.items || []
  const funds = all.filter((f) => f.extra?.kind !== 'portal')
  const portals = all.filter((f) => f.extra?.kind === 'portal')
  const rows = useMemo(() => funds.filter((f) => {
    const el: string[] = Array.isArray(f.extra?.eligibility) ? f.extra.eligibility : []
    const lo = f.extra?.amount_min ?? 0, hi = f.extra?.amount_max ?? Infinity
    return (w === 'all' || el.length === 0 || el.includes(w))
      && (!amt || (lo <= amt * 1.5 && hi >= amt * 0.5))
      && (dl > 900 || (f.closes_at && daysUntil(f.closes_at) <= dl))
      && (!ar || !f.council || f.council.slug === ar)
      && (!q || `${f.title} ${f.summary} ${f.extra?.funder}`.toLowerCase().includes(q.toLowerCase()))
  }), [funds, w, amt, dl, ar, q])

  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 28 }}>
        <div className="wrap stack gap-24">
          <div className="stack gap-12"><h1 className="h1">Find funding</h1><p className="lede">Grants and support you can apply for in Northern Ireland. Start with who the money is for.</p></div>
          <div role="group" aria-label="Who is applying?" className="row gap-8">
            {WHO.map(([id, label]) => <button key={id} type="button" className="chip" aria-pressed={w === id} onClick={() => setW(id)} style={w === id ? { background: '#0A5F66', borderColor: '#0A5F66' } : undefined}>{label}</button>)}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12, maxWidth: 1100 }}>
            <div className="field"><label htmlFor="fq">Search</label><input id="fq" className="input" style={{ minHeight: 50, fontSize: 17 }} type="search" placeholder="e.g. sport, heritage" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <div className="field"><label htmlFor="amt">How much do you need?</label><select id="amt" className="select" value={amt} onChange={(e) => setAmt(+e.target.value)}>
              <option value={0}>Any amount</option><option value={1000}>About £1,000</option><option value={10000}>About £10,000</option><option value={50000}>About £50,000</option><option value={250000}>£250,000 or more</option></select></div>
            <div className="field"><label htmlFor="dl">Deadline</label><select id="dl" className="select" value={dl} onChange={(e) => setDl(+e.target.value)}>
              <option value={999}>Any time</option><option value={31}>In the next month</option><option value={92}>In the next 3 months</option></select></div>
            <div className="field"><label htmlFor="ar">Area</label><select id="ar" className="select" value={ar} onChange={(e) => setAr(e.target.value)}>
              <option value="">All of Northern Ireland</option>{(councils.data || []).map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}</select></div>
          </div>
        </div>
      </section>
      <section aria-label="Results" className="section" style={{ paddingTop: 8, paddingBottom: 64 }}>
        <div className="wrap stack gap-12">
          <p role="status" style={{ fontWeight: 700, fontSize: 20 }}>{res.loading ? 'Loading…' : `${plural(rows.length, 'fund')} you could apply for`}</p>
          {res.error && <ErrorBox error={res.error} />}
          {res.loading && Array.from({ length: 4 }, (_, i) => <div key={i} className="skeleton" style={{ height: 130 }} />)}
          {rows.map((f) => <FundRow key={f.id} f={f} open={open === f.id} toggle={() => setOpen(open === f.id ? '' : f.id)} />)}
          {!res.loading && !rows.length && <div className="empty"><h2 className="h4">Nothing matches right now</h2><p className="muted">Try “Any amount”, or a later deadline. New funding is added every week.</p></div>}
        </div>
      </section>
      {portals.length > 0 && (
        <section className="section" style={{ paddingTop: 0, paddingBottom: 104 }}>
          <div className="wrap stack gap-16">
            <div><h2 className="h3">More places to look</h2><p className="muted" style={{ marginTop: 6 }}>These funders run several schemes through the year. Check their pages for what’s open.</p></div>
            <div className="grid-cards">
              {portals.map((p) => <a key={p.id} href={p.url} target="_blank" rel="noopener" className="card lift stack gap-8" style={{ color: 'var(--ink)', textDecoration: 'none' }}><strong style={{ fontSize: 19 }}>{p.title}</strong><span className="muted">{p.summary}</span></a>)}
            </div>
          </div>
        </section>
      )}
    </Page>
  )
}

const ELIG: Record<string, string> = { individual: 'individuals', community_group: 'community groups', charity: 'charities', business: 'businesses', farm: 'farms', public_body: 'public bodies' }

function FundRow({ f, open, toggle }: { f: Item; open: boolean; toggle: () => void }) {
  const a = amount(f)
  const el: string[] = Array.isArray(f.extra?.eligibility) ? f.extra.eligibility : []
  return (
    <article className="card row" style={{ alignItems: 'center', gap: '18px 36px', padding: '26px 28px' }}>
      <p style={{ flex: '0 1 250px', fontFamily: 'var(--display)', fontWeight: 700, fontSize: a.length > 14 ? 28 : 36, lineHeight: 1.05, letterSpacing: '-0.03em', color: '#0A5F66' }}>
        <span style={{ display: 'block', fontFamily: 'var(--body)', fontSize: 16, fontWeight: 600, letterSpacing: 0, lineHeight: 1.5, color: 'var(--ink-3)' }}>{a ? (a.startsWith('Up') ? 'Grants' : a.includes(' to ') ? 'Between' : 'Grants of') : 'Amount'}</span>
        {a ? a.replace(/^Up to /, 'up to ') : 'Varies'}
      </p>
      <div style={{ flex: '1 1 400px', minWidth: 0 }} className="stack gap-8">
        <h2 style={{ fontSize: 22, lineHeight: 1.25 }}><Link to={itemHref(f)} style={{ color: 'var(--ink)' }}>{f.title}</Link></h2>
        {f.summary && f.summary !== f.title && <p className="muted" style={{ display: '-webkit-box', WebkitLineClamp: open ? 20 : 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{f.summary}</p>}
        <p className="small">From <strong>{f.extra?.funder || f.source.name}</strong>.{el.length > 0 && <> For {el.map((e) => ELIG[e] || e).join(', ')}.</>}</p>
      </div>
      <div className="stack gap-8" style={{ alignItems: 'flex-end', flex: '0 0 auto' }}>
        <Pill pill={closesPill(f.closes_at) || { text: 'Open', bg: '#D9F0F1', fg: '#0A5F66' }} />
        <button type="button" className="btn ghost" aria-expanded={open} onClick={toggle} style={{ minHeight: 44 }}>{open ? 'Hide steps' : 'How to apply'}</button>
      </div>
      {open && (
        <ol style={{ flexBasis: '100%', margin: 0, paddingLeft: 24, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <li>Check the funder’s rules to make sure you can apply.</li><li>Have your bank details and a short plan ready.</li>
          <li>Fill in the form on <a href={f.url} target="_blank" rel="noopener">the funder’s own website</a>.</li>
        </ol>
      )}
    </article>
  )
}
