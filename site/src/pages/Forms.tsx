import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Page } from '../components/Layout'
import { TypeIcon, useAsync, useTitle } from '../components/ui'
import { LIVE, NO_API_MESSAGE, confirm, deleteMe, getItem, getPrefs, RADII, report, savePrefs, submitEvent, unsubscribe, type Prefs } from '../lib/api'
import { TYPE_META } from '../lib/format'
import type { ItemType } from '../lib/types'

const PinPicker = lazy(() => import('../components/PinPicker'))
const TYPES: ItemType[] = ['consultation', 'planning', 'roadworks', 'council_meeting', 'event', 'funding']
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function Shell({ title, lede, children }: { title: string; lede?: React.ReactNode; children?: React.ReactNode }) {
  useTitle(title)
  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 120 }}>
        <div className="wrap stack gap-24" style={{ maxWidth: 820 }}>
          <div className="stack gap-12"><h1 className="h1">{title}</h1>{lede && <p className="lede">{lede}</p>}</div>
          {children}
        </div>
      </section>
    </Page>
  )
}

function Offline() {
  return <div className="card" style={{ background: '#FDF0D0', borderColor: '#F3DDA0' }}><p>{NO_API_MESSAGE}</p></div>
}

// ------------------------------------------------------------------ confirm

export function Confirm() {
  const [p] = useSearchParams()
  const token = p.get('token') || ''
  const r = useAsync(() => confirm(token), [token])
  return (
    <Shell title={r.loading ? 'Confirming…' : r.error ? 'That link didn’t work' : 'You’re all set'}
      lede={r.error ? r.error.message : r.loading ? '' : 'Your first summary arrives on Sunday morning. Every email has a link to change or stop it.'}>
      {!r.loading && !r.error && <Link to="/area" className="btn" style={{ alignSelf: 'flex-start' }}>See your area now</Link>}
    </Shell>
  )
}

// ------------------------------------------------------------------ preferences

export function Preferences() {
  const [p] = useSearchParams()
  const token = p.get('token') || ''
  const [prefs, setPrefs] = useState<Prefs | null>(null)
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState('')
  const [gone, setGone] = useState(false)
  useEffect(() => {
    if (!token || !LIVE) return
    getPrefs(token).then((x) => { setPrefs(x); if (p.get('unsubscribe') === '1' && x.active) unsubscribe(token).then(() => setPrefs({ ...x, active: false })) }, (e) => setErr(e.message))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])
  if (!LIVE) return <Shell title="Your email settings"><Offline /></Shell>
  if (!token) return <Shell title="Your email settings" lede="Open the “Change what you get” link at the bottom of any Cervitas email. It takes you straight to your settings, with no password." />
  if (err) return <Shell title="Your email settings" lede={err} />
  if (gone) return <Shell title="Done. We’ve deleted your details." lede="We no longer hold your email address or postcode. You’re welcome back any time." />
  if (!prefs) return <Shell title="Your email settings"><div className="skeleton" style={{ height: 300 }} /></Shell>
  const toggle = (t: string) => setPrefs({ ...prefs, types: prefs.types.includes(t) ? prefs.types.filter((x) => x !== t) : [...prefs.types, t] })
  return (
    <Shell title="Your email settings" lede="You came here from a private link in your email, so there’s no password. Change anything, then press save.">
      <section className="card stack gap-12"><h2 className="h4">Your area</h2>
        <div className="field"><label htmlFor="ppc">Postcode</label><input id="ppc" className="input" value={prefs.postcode} onChange={(e) => setPrefs({ ...prefs, postcode: e.target.value })} style={{ maxWidth: 300 }} /></div>
        <p className="muted">{prefs.council}</p></section>
      <section className="card stack gap-12"><h2 className="h4">What you hear about</h2>
        <div className="row gap-8">{TYPES.map((t) => <button key={t} type="button" className="chip" aria-pressed={prefs.types.includes(t)} onClick={() => toggle(t)} style={{ display: 'flex', alignItems: 'center', gap: 8 }}><TypeIcon kind={t} size={26} />{TYPE_META[t].short}</button>)}</div></section>
      <section className="card stack gap-12"><h2 className="h4">How often</h2>
        <div className="seg" style={{ alignSelf: 'flex-start', flexWrap: 'wrap' }}>
          <button type="button" aria-pressed={prefs.frequency === 'weekly'} onClick={() => setPrefs({ ...prefs, frequency: 'weekly', radius_km: prefs.radius_km < 2 ? 10 : prefs.radius_km })}>Every week</button>
          <button type="button" aria-pressed={prefs.frequency === 'monthly'} onClick={() => setPrefs({ ...prefs, frequency: 'monthly', radius_km: prefs.radius_km < 2 ? 10 : prefs.radius_km })}>Every month</button>
          <button type="button" aria-pressed={prefs.frequency === 'daily'} onClick={() => setPrefs({ ...prefs, frequency: 'daily', radius_km: prefs.radius_km > 2 ? 1 : prefs.radius_km })}>Street alerts</button>
        </div>
        {prefs.frequency === 'daily' && <p className="muted" style={{ margin: 0 }}>An email only on days something new turns up near you: planning, roadworks and events.</p>}
        <div className="field" style={{ maxWidth: 360 }}>
          <label htmlFor="prad">{prefs.frequency === 'daily' ? 'How close to your postcode?' : 'Planning and roadworks within'}</label>
          <select id="prad" className="select" value={prefs.radius_km} onChange={(e) => setPrefs({ ...prefs, radius_km: +e.target.value })}>
            {RADII.some(([km]) => km === prefs.radius_km) ? null : <option value={prefs.radius_km}>{prefs.radius_km} km</option>}
            {RADII.map(([km, label]) => <option key={km} value={km}>{label}</option>)}
          </select>
        </div></section>
      <div className="row gap-12" style={{ alignItems: 'center' }}>
        <button type="button" className="btn blue" onClick={async () => { setSaved(''); try { setPrefs(await savePrefs(token, { postcode: prefs.postcode, types: prefs.types, frequency: prefs.frequency, radius_km: prefs.radius_km, active: true })); setSaved('Saved.') } catch (e: any) { setSaved(e.message) } }}>Save my changes</button>
        <span role="status" style={{ fontWeight: 700 }}>{saved}</span>
      </div>
      <section className="card stack gap-12" style={{ borderColor: '#F0C9BC' }}><h2 className="h4">Stop these emails</h2>
        <p>{prefs.active ? 'You can stop any time. You can also delete everything we hold about you.' : 'Your emails are stopped. Turn them back on by saving your settings.'}</p>
        <div className="row gap-8">
          {prefs.active && <button type="button" className="btn ghost" onClick={async () => { await unsubscribe(token); setPrefs({ ...prefs, active: false }) }}>Unsubscribe</button>}
          <button type="button" className="btn ghost" style={{ color: '#A12A12' }} onClick={async () => { if (window.confirm('Delete your email address and settings for good?')) { await deleteMe(token); setGone(true) } }}>Delete my details</button>
        </div></section>
    </Shell>
  )
}

// ------------------------------------------------------------------ submit event

export function SubmitEvent() {
  const [f, setF] = useState({ title: '', date: '', start: '', end: '', place: '', description: '', organiser: '', email: '', website: '' })
  const [pin, setPin] = useState<{ lat: number; lng: number } | null>(null)
  const [err, setErr] = useState('')
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value })
  if (done) return <Shell title="Thank you. We’ve got it." lede="We’ll check your event and email you when it’s live."><button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={() => { setDone(false); setF({ ...f, title: '', description: '' }) }}>Add another event</button></Shell>
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr('')
    if (f.title.trim().length < 4) return setErr('Please give your event a name.')
    if (!f.date) return setErr('Please pick a date.')
    if (!pin) return setErr('Tap the map to show where it is.')
    if (!f.organiser.trim()) return setErr('Please tell us who is running it.')
    if (!EMAIL_RE.test(f.email)) return setErr('Please check your email address.')
    setBusy(true)
    try {
      const starts = new Date(`${f.date}T${f.start || '10:00'}`).toISOString()
      const ends = f.end ? new Date(`${f.date}T${f.end}`).toISOString() : null
      await submitEvent({ title: f.title, starts_at: starts, ends_at: ends, location: { ...pin, label: f.place }, description: f.description, contact_email: f.email, organiser: f.organiser, website: f.website || null })
      setDone(true)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <Shell title="Add your event" lede="Coffee mornings, church events, classes, fundraisers. It’s free. Someone on our team checks each one before it appears.">
      {!LIVE && <Offline />}
      <form onSubmit={submit} className="stack gap-16">
        <div className="field"><label htmlFor="et">What’s it called?</label><input id="et" className="input" value={f.title} onChange={set('title')} /></div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12 }}>
          <div className="field"><label htmlFor="ed">Date</label><input id="ed" type="date" className="input" value={f.date} onChange={set('date')} /></div>
          <div className="field"><label htmlFor="es">Starts</label><input id="es" type="time" className="input" value={f.start} onChange={set('start')} /></div>
          <div className="field"><label htmlFor="ee">Ends</label><input id="ee" type="time" className="input" value={f.end} onChange={set('end')} /></div>
        </div>
        <div className="field"><label htmlFor="ep">Where is it?</label><input id="ep" className="input" placeholder="e.g. West Church Hall, Ballymena" value={f.place} onChange={set('place')} /></div>
        <div style={{ position: 'relative', height: 320, borderRadius: 20, overflow: 'hidden', border: '1px solid var(--line-2)' }}>
          <Suspense fallback={<div className="skeleton" style={{ height: '100%' }} />}><PinPicker value={pin} onChange={setPin} /></Suspense>
          {!pin && <span style={{ position: 'absolute', left: 12, top: 12, padding: '6px 12px', borderRadius: 999, background: '#fff', fontWeight: 700, fontSize: 15, boxShadow: '0 6px 16px rgba(15,23,42,.15)' }}>Tap the map to drop a pin</span>}
        </div>
        <div className="field"><label htmlFor="ex">Tell people about it</label><textarea id="ex" className="textarea" value={f.description} onChange={set('description')} /><p className="muted small" style={{ marginTop: 4 }}>What happens, what it costs, and if there’s parking or a ramp.</p></div>
        <div className="field"><label htmlFor="eo">Who is running it?</label><input id="eo" className="input" value={f.organiser} onChange={set('organiser')} /></div>
        <div className="field"><label htmlFor="ew">Website or Facebook page (optional)</label><input id="ew" className="input" type="url" value={f.website} onChange={set('website')} /></div>
        <div className="field"><label htmlFor="em2">Your email address</label><input id="em2" className="input" type="email" autoComplete="email" value={f.email} onChange={set('email')} /><p className="muted small" style={{ marginTop: 4 }}>Only our team sees this. We’ll tell you when your event is live.</p></div>
        {err && <p role="alert" className="err">{err}</p>}
        <button type="submit" className="btn blue" disabled={busy || !LIVE} style={{ alignSelf: 'flex-start', minHeight: 58 }}>{busy ? 'Sending…' : 'Send my event'}</button>
      </form>
    </Shell>
  )
}

// ------------------------------------------------------------------ report

const PROBLEMS = ['A date or time is wrong', 'It’s in the wrong place', 'The summary is misleading', 'A link is broken', 'Something else']

export function Report() {
  const [p] = useSearchParams()
  const itemId = p.get('item')
  const item = useAsync(() => (itemId ? getItem(itemId) : Promise.resolve(null)), [itemId])
  const [kind, setKind] = useState(PROBLEMS[0])
  const [msg, setMsg] = useState('')
  const [email, setEmail] = useState('')
  const [err, setErr] = useState('')
  const [done, setDone] = useState(false)
  if (done) return <Shell title="Thank you" lede="A real person will read this and check the official source." />
  return (
    <Shell title="Spotted a mistake?" lede={<>Tell us and we’ll fix it. We list what we got wrong on our <Link to="/corrections">corrections page</Link>.</>}>
      <p className="card">Need to report a pothole, a missed bin or a crime? We can’t do that, but we can show you <Link to="/understand">who to contact</Link>.</p>
      {!LIVE && <Offline />}
      <form className="stack gap-16" onSubmit={async (e) => {
        e.preventDefault(); setErr('')
        if (msg.trim().length < 5) return setErr('Please tell us a little about what’s wrong.')
        try { await report({ item_id: itemId, message: `[${kind}] ${msg}${item.data ? `\n\nItem: ${item.data.title}` : ''}`, email: email || null }); setDone(true) } catch (er: any) { setErr(er.message) }
      }}>
        {item.data && <p className="row gap-12" style={{ alignItems: 'center' }}><TypeIcon kind={item.data.type} size={36} /><span>About: <strong>{item.data.title}</strong></span></p>}
        <fieldset style={{ border: 0, padding: 0, margin: 0 }}><legend className="lbl">What’s the problem?</legend>
          <div className="row gap-8">{PROBLEMS.map((k) => <button key={k} type="button" className="chip" aria-pressed={kind === k} onClick={() => setKind(k)}>{k}</button>)}</div></fieldset>
        <div className="field"><label htmlFor="rm">Tell us what’s wrong</label><textarea id="rm" className="textarea" value={msg} onChange={(e) => setMsg(e.target.value)} /><p className="muted small" style={{ marginTop: 4 }}>If you can, say which page it’s on.</p></div>
        <div className="field"><label htmlFor="re">Your email address (you can leave this blank)</label><input id="re" className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} /><p className="muted small" style={{ marginTop: 4 }}>Only if you’d like a reply.</p></div>
        {err && <p role="alert" className="err">{err}</p>}
        <button type="submit" className="btn blue" disabled={!LIVE} style={{ alignSelf: 'flex-start', minHeight: 58 }}>Send</button>
      </form>
    </Shell>
  )
}


