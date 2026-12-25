import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import SourceText from '../components/SourceText'
import { Page } from '../components/Layout'
import { ErrorBox, ItemRow, Pill, TypeIcon, useAsync, useTitle } from '../components/ui'
import { getItem } from '../lib/api'
import { TYPE_META, amount, date, dateRange, present } from '../lib/format'
import type { Item } from '../lib/types'
import { label } from './Consultations'

const BACK: Record<string, [string, string]> = {
  consultation: ['/consultations', 'Back to all consultations'], funding: ['/funding', 'Back to all funding'],
  council_meeting: ['/councils', 'Back to councils'],
}

function ics(i: Item) {
  const when = i.closes_at || i.starts_at
  if (!when) return null
  const d = new Date(when)
  const day = (x: Date) => x.toISOString().slice(0, 10).replace(/-/g, '')
  const remind = i.closes_at ? new Date(d.getTime() - 7 * 864e5) : d
  const body = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Cervitas NI//EN', 'BEGIN:VEVENT', `UID:${i.id}@cervitasni`,
    `DTSTAMP:${new Date().toISOString().replace(/[-:]/g, '').slice(0, 15)}Z`, `DTSTART;VALUE=DATE:${day(remind)}`,
    `SUMMARY:${(i.closes_at ? 'Closes soon: ' : '') + i.title.replace(/[,;]/g, ' ')}`, `URL:${i.url}`,
    `DESCRIPTION:${(i.closes_at ? `Closes ${date(i.closes_at, { year: true })}. ` : '') + i.url}`, 'END:VEVENT', 'END:VCALENDAR'].join('\r\n')
  return URL.createObjectURL(new Blob([body], { type: 'text/calendar' }))
}

export default function ItemPage() {
  const { id = '' } = useParams()
  const it = useAsync(() => getItem(id), [id])
  useTitle(it.data?.title || '')
  return (
    <Page>
      {it.loading && <section className="section"><div className="wrap stack gap-16"><div className="skeleton" style={{ height: 60, maxWidth: 700 }} /><div className="skeleton" style={{ height: 300 }} /></div></section>}
      {it.error && <section className="section"><div className="wrap narrow"><ErrorBox error={it.error.message === 'Not found' ? new Error('We couldn’t find that notice. It may have closed and been removed.') : it.error} /></div></section>}
      {it.data && <Body i={it.data} />}
    </Page>
  )
}

function Body({ i }: { i: Item }) {
  const ex = i.extra || {}
  const p = present(i)
  const [cal, setCal] = useState<string | null>(null)
  const [back, backLabel] = BACK[i.type] || ['/map', 'Back to the map']
  const official = ex.respond_url || i.url
  const host = (() => { try { return new URL(official).hostname.replace(/^www\./, '') } catch { return 'the official site' } })()
  // The summariser writes a short phrase ("Farmers and landowners"); older data may hold a list.
  const rawWho = ex.who_affected as unknown
  const who = (Array.isArray(rawWho) ? rawWho : typeof rawWho === 'string' && rawWho.trim() ? [rawWho] : []).filter((w): w is string => typeof w === 'string')
  const summary = i.summary && i.summary !== p.title ? i.summary : ''
  // Planning: the source's text is just the proposal, shown below as the official description.
  const body = i.type !== 'planning' && i.body && i.body.length > (summary?.length || 0) + 40 ? i.body : ''
  const facts: [string, React.ReactNode][] = []
  if (i.type === 'planning') {
    // The title may be our plain-English version; objections and the planning portal use the official wording.
    const wording = ex.proposal || ex.source_title
    if (wording && wording !== i.title) facts.push(['Official description', wording])
    facts.push(['Reference', ex.reference], ['Address', ex.address], ['Type', ex.application_type], ['Status', ex.application_status], ['Received', date(ex.received || i.published_at, { year: true })])
    if (ex.decision) facts.push(['Decision', `${ex.decision}${ex.decision_date ? `, ${date(ex.decision_date, { year: true })}` : ''}`])
  }
  if (i.type === 'roadworks') facts.push(['When', dateRange(i.starts_at, i.ends_at)], ['Where', i.location?.label], ['Reason', ex.reason], ['Expect', ex.delay], ['Diversion', ex.diversion])
  if (i.type === 'event') facts.push(['When', i.ends_at && i.status === 'current' ? `Until ${date(i.ends_at)}` : date(i.starts_at, { weekday: true, time: true, year: true })], ['Where', ex.venue || i.location?.label], ['Organised by', ex.organiser_name || i.source.name])
  if (i.type === 'council_meeting') facts.push(['When', date(i.starts_at, { weekday: true, time: true, year: true })], ['Council', i.council?.name], ['Where', i.location?.label])
  if (i.type === 'funding') facts.push(['How much', amount(i)], ['From', ex.funder || i.source.name], ['Who can apply', ex.who_can_apply || (Array.isArray(ex.eligibility) ? ex.eligibility.join(', ') : ex.eligibility)], ['Deadline', i.closes_at ? date(i.closes_at, { year: true }) : 'Open, no fixed deadline'])
  const docs = (Array.isArray(ex.documents) ? ex.documents : []) as { title?: string; url: string; kind?: string }[]

  return (
    <article className="section" style={{ paddingTop: 24, paddingBottom: 96 }}>
      <div className="wrap stack" style={{ gap: 40 }}>
        <div className="stack gap-16" style={{ maxWidth: 940 }}>
          <Link to={back} style={{ fontWeight: 700, minHeight: 44, display: 'flex', alignItems: 'center' }}>← {backLabel}</Link>
          <div className="row gap-12" style={{ alignItems: 'center' }}>
            <TypeIcon kind={i.type} size={44} />
            <span style={{ fontWeight: 700 }}>{ex.body_name || (i.type === 'consultation' ? i.source.name : TYPE_META[i.type].label)}</span>
            <Pill pill={p.pill} />
          </div>
          <h1 className="h1" style={{ fontSize: 'clamp(34px, 4.4vw, 60px)', overflowWrap: 'anywhere' }}>{p.title}</h1>
          {p.title !== i.title && <p className="muted">{i.title}</p>}
        </div>
        <div className="row" style={{ gap: '40px 64px', alignItems: 'flex-start' }}>
          <div className="stack" style={{ flex: '1 1 560px', minWidth: 0, gap: 32 }}>
            {summary && <section className="stack gap-8"><h2 className="h3" style={{ fontSize: 28 }}>What’s this about?</h2><p style={{ fontSize: 20, lineHeight: 1.6 }}>{summary}</p></section>}
            {who && who.length > 0 && <section className="stack gap-8"><h2 className="h3" style={{ fontSize: 28 }}>Who does it affect?</h2><ul style={{ margin: 0, paddingLeft: 24 }}>{who.map((w) => <li key={w}>{w}</li>)}</ul></section>}
            {facts.filter(([, v]) => v).length > 0 && (
              <dl style={{ margin: 0, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(240px, 100%), 1fr))', gap: '18px 32px' }}>
                {facts.filter(([, v]) => v).map(([k, v]) => <div key={k} style={{ borderTop: '2px solid var(--ink)', paddingTop: 10 }}><dt className="muted">{k}</dt><dd style={{ margin: 0, fontWeight: 600, fontSize: 19, overflowWrap: 'anywhere' }}>{v}</dd></div>)}
              </dl>
            )}
            {i.type === 'consultation' && (
              <section className="stack gap-8"><h2 className="h3" style={{ fontSize: 28 }}>How do I respond?</h2>
                <ol style={{ margin: 0, paddingLeft: 24, display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <li>Open the official page using the button on this page.</li><li>Read the questions. You don’t have to answer them all.</li>
                  <li>Write in your own words. Short answers count.</li><li>Send it before the closing date.</li>
                </ol></section>
            )}
            {i.type === 'planning' && (
              <section className="stack gap-8"><h2 className="h3" style={{ fontSize: 28 }}>How do I comment?</h2>
                <p>Open the application on the planning portal and use “Make a comment”. Say how it would affect you, for example light, noise, traffic or parking. Comments are usually welcome for at least 14 days after the application is advertised.</p></section>
            )}
            {body && <details><summary style={{ fontWeight: 700, cursor: 'pointer', minHeight: 44 }}>Full text from the source</summary><div style={{ marginTop: 12, color: 'var(--ink-2)' }}><SourceText text={body} base={i.url} /></div></details>}
            {docs.length > 0 && <section className="stack gap-8"><h2 className="h3" style={{ fontSize: 28 }}>Documents</h2>{docs.slice(0, 12).map((d) => <a key={d.url} href={d.url} target="_blank" rel="noopener">{d.title || d.kind || d.url}</a>)}</section>}
            {i.topics.length > 0 && <p className="muted">Topics: {i.topics.map(label).join(', ')}</p>}
            <p className="muted" style={{ fontSize: 16 }}>We wrote this summary to make things easier. The official page is the one that counts. <Link to={`/report?item=${i.id}`}>Tell us if something is wrong</Link>.</p>
          </div>
          <aside style={{ flex: '0 1 400px', minWidth: 280, position: 'sticky', top: 20 }}>
            <div className="card stack gap-16" style={{ padding: 28 }}>
              <a href={official} target="_blank" rel="noopener" className="btn blue" style={{ minHeight: 58, fontSize: 19 }}>
                {i.type === 'consultation' ? 'Respond on the official site' : i.type === 'funding' ? 'Apply on the funder’s site' : i.type === 'planning' ? 'Open on the planning portal' : 'Open the official page'}
              </a>
              <p className="muted small">Opens {host} in a new tab.</p>
              {(i.closes_at || i.starts_at) && (
                <>
                  <h2 style={{ fontSize: 20 }}>Key dates</h2>
                  <ol style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 14 }}>
                    {i.published_at && <li><strong>{i.type === 'planning' ? 'Received' : 'Opened'}</strong> <span className="muted">{date(i.published_at, { year: true })}</span></li>}
                    {i.starts_at && i.type !== 'consultation' && <li><strong>{i.type === 'roadworks' ? 'Starts' : 'Starts'}</strong> <span className="muted">{date(i.starts_at, { weekday: true, time: true, year: true })}</span></li>}
                    {i.closes_at && <li><strong>Closes {date(i.closes_at, { year: true })}</strong><br /><span className="muted">Last day to {i.type === 'funding' ? 'apply' : 'send your views'}</span></li>}
                    {i.type === 'consultation' && <li><strong>What happens next</strong><br /><span className="muted">The public body reads the replies and says what it plans to do.</span></li>}
                  </ol>
                  {cal ? <a className="btn ghost" href={cal} download={`${i.id}.ics`}>Download the reminder</a>
                    : <button type="button" className="btn ghost" onClick={() => setCal(ics(i))}>{i.closes_at ? 'Remind me before it closes' : 'Add to my calendar'}</button>}
                </>
              )}
              {i.location && <Link to={`/map?id=${i.id}&near=${i.location.lat},${i.location.lng}`} style={{ fontWeight: 700 }}>See it on the map</Link>}
              {i.council && <Link to={`/councils/${i.council.slug}`}>{i.council.name} council page</Link>}
            </div>
          </aside>
        </div>
        {i.related && i.related.length > 0 && (
          <section className="stack gap-16"><h2 className="h3">Related</h2><div className="grid-rows">{i.related.map((r) => <ItemRow key={r.id} item={r} />)}</div></section>
        )}
      </div>
    </article>
  )
}
