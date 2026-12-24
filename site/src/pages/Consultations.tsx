import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Page } from '../components/Layout'
import { ErrorBox, Pill, useAsync, useTitle } from '../components/ui'
import { getTopics, listItems, rememberedArea } from '../lib/api'
import { closesPill, date, itemHref, plural } from '../lib/format'
import type { Item } from '../lib/types'

const PAGE = 24

function asking(i: Item): 'department' | 'council' | 'assembly' | 'uk' | 'other' {
  const n = `${i.extra?.body_name || ''} ${i.source.name}`.toLowerCase()
  if (i.extra?.scope === 'uk') return 'uk'
  if (i.council || n.includes('council')) return 'council'
  if (n.includes('assembly')) return 'assembly'
  if (n.includes('department') || i.source.id.startsWith('dept-') || n.includes('executive office')) return 'department'
  return 'other'
}

export default function Consultations() {
  useTitle('Have your say')
  const [p, setP] = useSearchParams()
  const area = rememberedArea()
  const q = p.get('q') || '', topic = p.get('topic') || '', body = p.get('body') || '', status = p.get('status') || 'open'
  const sort = p.get('sort') || 'closing', view = p.get('view') || 'cards', mine = p.get('mine') === '1', uk = p.get('uk') === '1'
  const [shown, setShown] = useState(PAGE)
  const set = (k: string, v: string) => { const n = new URLSearchParams(p); v ? n.set(k, v) : n.delete(k); setP(n, { replace: true }); setShown(PAGE) }
  const topics = useAsync(getTopics, [])
  const res = useAsync(() => listItems({ type: 'consultation', limit: 5000, sort: sort === 'new' ? 'newest' : 'closing',
    status: status === 'soon' ? 'closing_soon' : status || undefined, q: q || undefined, topic: topic || undefined }), [q, topic, status, sort])

  const rows = useMemo(() => {
    let r = res.data?.items || []
    if (!uk) r = r.filter((i) => i.extra?.scope !== 'uk')
    if (body) r = r.filter((i) => asking(i) === body)
    if (mine && area?.council) r = r.filter((i) => !i.council || i.council.slug === area.council!.slug)
    return r
  }, [res.data, uk, body, mine, area])

  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 28 }}>
        <div className="wrap row" style={{ gap: '24px 56px', alignItems: 'flex-end' }}>
          <div className="stack gap-12" style={{ flex: '1 1 440px' }}>
            <h1 className="h1">Have your say</h1>
            <p className="lede">Before public bodies change something, they often have to ask you first. These are open now. Anyone can reply.</p>
          </div>
          <div className="stack gap-12" style={{ flex: '1 1 560px' }}>
            <div className="field"><label htmlFor="q">Search consultations</label>
              <input id="q" className="input" type="search" placeholder="Try schools, buses or farming" defaultValue={q}
                onChange={(e) => { const v = e.target.value; window.clearTimeout((window as any).__cq); (window as any).__cq = window.setTimeout(() => set('q', v), 250) }} /></div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 10 }}>
              <div className="field"><label htmlFor="topic">Topic</label>
                <select id="topic" className="select" value={topic} onChange={(e) => set('topic', e.target.value)}>
                  <option value="">All topics</option>
                  {(topics.data || []).filter((t) => t.count > 0).map((t) => <option key={t.slug} value={t.slug}>{t.label}</option>)}
                </select></div>
              <div className="field"><label htmlFor="body">Who is asking</label>
                <select id="body" className="select" value={body} onChange={(e) => set('body', e.target.value)}>
                  <option value="">Everyone</option><option value="department">Government departments</option><option value="council">Councils</option>
                  <option value="assembly">The Assembly</option><option value="other">Other public bodies</option>{uk && <option value="uk">UK Government</option>}
                </select></div>
              <div className="field"><label htmlFor="status">Status</label>
                <select id="status" className="select" value={status} onChange={(e) => set('status', e.target.value === 'open' ? '' : e.target.value || 'all')}>
                  <option value="open">Open now</option><option value="soon">Closing in 2 weeks</option><option value="upcoming">Opening soon</option><option value="closed">Closed</option><option value="all">Show all</option>
                </select></div>
              <div className="field"><label htmlFor="sort">Sort by</label>
                <select id="sort" className="select" value={sort} onChange={(e) => set('sort', e.target.value === 'closing' ? '' : e.target.value)}>
                  <option value="closing">Closing soonest</option><option value="new">Newest first</option>
                </select></div>
            </div>
            <div className="row" style={{ gap: '0 24px' }}>
              {area?.council && <label className="check"><input type="checkbox" checked={mine} onChange={() => set('mine', mine ? '' : '1')} />Only ones that affect {area.place_name || area.council.name}</label>}
              <label className="check"><input type="checkbox" checked={uk} onChange={() => set('uk', uk ? '' : '1')} />Include UK-wide consultations</label>
            </div>
          </div>
        </div>
      </section>
      <section aria-label="Results" className="section" style={{ paddingTop: 8, paddingBottom: 104 }}>
        <div className="wrap stack gap-16">
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <p role="status" style={{ fontWeight: 700, fontSize: 20 }}>{res.loading ? 'Loading…' : plural(rows.length, 'consultation')}</p>
            <div role="group" aria-label="Layout" className="seg">
              <button type="button" aria-pressed={view === 'cards'} onClick={() => set('view', '')}>Cards</button>
              <button type="button" aria-pressed={view === 'list'} onClick={() => set('view', 'list')}>Compact list</button>
            </div>
          </div>
          {res.error && <ErrorBox error={res.error} />}
          {res.loading && <div className="grid-cards">{Array.from({ length: 6 }, (_, i) => <div key={i} className="skeleton" style={{ height: 240 }} />)}</div>}
          {!res.loading && !rows.length && (
            <div className="empty stack gap-12" style={{ alignItems: 'center' }}>
              <h2 className="h4">Nothing matches those filters</h2><p className="muted">Try a different word, or clear the filters to see everything.</p>
              <button type="button" className="btn" onClick={() => setP({}, { replace: true })}>Clear filters</button>
            </div>
          )}
          {view === 'cards' ? (
            <div className="grid-cards">
              {rows.slice(0, shown).map((c) => (
                <Link key={c.id} to={itemHref(c)} className="lift card stack gap-12" style={{ color: 'var(--ink)', textDecoration: 'none', gap: 14 }}>
                  <Pill pill={c.status === 'upcoming' ? { text: `Opens ${date(c.starts_at)}`, bg: '#EEF1EE', fg: '#0F172A' } : closesPill(c.closes_at)} />
                  <strong className="h4" style={{ overflowWrap: 'anywhere' }}>{c.title}</strong>
                  {c.summary && c.summary !== c.title && <span className="muted" style={{ display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{c.summary}</span>}
                  <span style={{ marginTop: 'auto', fontSize: 16 }}><strong>{c.extra?.body_name || c.source.name}</strong>{c.topics.length > 0 && <><br /><span className="muted">{c.topics.slice(0, 2).map(label).join(', ')}</span></>}</span>
                </Link>
              ))}
            </div>
          ) : rows.length > 0 && (
            <div className="tbl-wrap"><table className="tbl">
              <thead><tr><th scope="col">Consultation</th><th scope="col">Who is asking</th><th scope="col">Topic</th><th scope="col">Closes</th></tr></thead>
              <tbody>{rows.slice(0, shown).map((c) => (
                <tr key={c.id}><th scope="row" style={{ fontWeight: 600 }}><Link to={itemHref(c)}>{c.title}</Link></th><td>{c.extra?.body_name || c.source.name}</td>
                  <td>{c.topics.slice(0, 2).map(label).join(', ')}</td><td style={{ whiteSpace: 'nowrap' }}><strong>{date(c.closes_at, { year: true })}</strong><br /><span className="muted small">{closesPill(c.closes_at)?.text}</span></td></tr>
              ))}</tbody>
            </table></div>
          )}
          {rows.length > shown && <button type="button" className="btn ghost" style={{ alignSelf: 'center' }} onClick={() => setShown(shown + PAGE * 2)}>Show more ({rows.length - shown} left)</button>}
        </div>
      </section>
    </Page>
  )
}

const TOPIC_LABELS: Record<string, string> = {}
export function label(slug: string) { return TOPIC_LABELS[slug] || slug.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase()) }
getTopics().then((ts) => ts.forEach((t) => { TOPIC_LABELS[t.slug] = t.label })).catch(() => {})
