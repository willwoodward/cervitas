import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Page } from '../components/Layout'
import { TypeIcon, useTitle } from '../components/ui'
import { LIVE, POSTCODE_RE, lookupArea, normalisePostcode, rememberArea, sendSample, subscribe } from '../lib/api'
import { TYPE_META } from '../lib/format'
import type { Area, ItemType } from '../lib/types'

const TYPES: ItemType[] = ['consultation', 'planning', 'roadworks', 'council_meeting', 'event', 'funding']
const RADII: [number, string][] = [[0.5, 'Your street (500 m)'], [1, 'Your neighbourhood (1 km)'], [2, 'About 2 km'], [5, 'Your town (5 km)'], [10, 'Your wider area (10 km)']]
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function Subscribe() {
  useTitle('Get the weekly email')
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [step, setStep] = useState(1)
  const [pc, setPc] = useState(params.get('postcode') || '')
  const [area, setArea] = useState<Area | null>(null)
  const [types, setTypes] = useState<Set<ItemType>>(new Set(TYPES))
  const [freq, setFreq] = useState<'weekly' | 'monthly' | 'daily'>('weekly')
  const [radius, setRadius] = useState(10)
  const [email, setEmail] = useState('')
  const [plan, setPlan] = useState<'free' | 'org'>('free')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')
  const total = 6

  useEffect(() => { setErr('') }, [step])

  async function next() {
    setErr('')
    if (step === 1) {
      if (!POSTCODE_RE.test(pc)) return setErr('Please enter a Northern Ireland postcode. It starts with BT, like BT42 1AA.')
      setBusy(true)
      try { const a = await lookupArea(normalisePostcode(pc)); setArea(a); rememberArea(a); setStep(2) } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
      return
    }
    if (step === 3 && !types.size) return setErr('Pick at least one thing to hear about.')
    if (step === 5 && LIVE && !EMAIL_RE.test(email)) return setErr('That email address doesn’t look quite right.')
    if (step === 6 && !LIVE) {
      // Preview: nothing is saved or sent. Show this week's email for their council, as it would arrive.
      const q = new URLSearchParams({ postcode: area!.postcode, ...(area!.council ? { council: area!.council.slug } : {}) })
      navigate(`/email?${q}`)
      return
    }
    if (step === 6) {
      setBusy(true)
      try {
        const r = await subscribe({ email, postcode: area!.postcode, types: [...types], topics: [], frequency: freq, radius_km: radius, plan })
        if (r.checkout_url) { window.location.href = r.checkout_url; return }
        setDone(r.message); setStep(7)
      } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
      return
    }
    setStep(step + 1)
  }


  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 120 }}>
        <div className="wrap stack gap-24" style={{ maxWidth: 760 }}>
          {!LIVE && step <= total && (
            <div className="demo-banner" role="note">
              <strong>Preview:</strong> sign-up isn’t open yet. Try the steps to see how it will work. Nothing is saved and no email is sent.
            </div>
          )}
          {step <= total && (
            <div className="stack gap-8">
              <p role="status" className="muted" style={{ fontWeight: 600 }}>Step {step} of {total}</p>
              <div aria-hidden="true" style={{ height: 8, borderRadius: 99, background: '#E4E8E4' }}><div style={{ width: `${(step / total) * 100}%`, height: '100%', borderRadius: 99, background: 'var(--blue)', transition: 'width .3s' }} /></div>
            </div>
          )}
          {step === 1 && (
            <div className="stack gap-16">
              <h1 className="h1">Where do you live?</h1><p className="lede">We use your postcode to find your council and what’s near you.</p>
              <div className="field"><label htmlFor="pc">Your postcode</label><input id="pc" className="input" autoComplete="postal-code" placeholder="e.g. BT42 1AA" value={pc} onChange={(e) => setPc(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && next()} style={{ maxWidth: 360 }} /></div>
            </div>
          )}
          {step === 2 && area && (
            <div className="stack gap-16">
              <h1 className="h1">Is this your area?</h1>
              <dl className="card" style={{ margin: 0, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 18 }}>
                {[['Council', area.council?.name], ['Council voting area (DEA)', area.dea?.name], ['Ward', area.ward], ['Postcode', area.postcode]].map(([k, v]) => <div key={k}><dt className="muted">{k}</dt><dd style={{ margin: 0, fontWeight: 700, fontSize: 20 }}>{v || '—'}</dd></div>)}
              </dl>
              <button type="button" className="btn ghost" style={{ alignSelf: 'flex-start' }} onClick={() => setStep(1)}>No, change postcode</button>
            </div>
          )}
          {step === 3 && (
            <div className="stack gap-16">
              <h1 className="h1">What do you want to hear about?</h1><p className="lede">Tap as many as you like. You can change these later.</p>
              <div role="group" aria-label="Types" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 10 }}>
                {TYPES.map((t) => { const on = types.has(t); return (
                  <button key={t} type="button" aria-pressed={on} onClick={() => setTypes((s) => { const n = new Set(s); on ? n.delete(t) : n.add(t); return n })}
                    style={{ display: 'flex', alignItems: 'center', gap: 14, padding: 14, borderRadius: 18, border: `2px solid ${on ? TYPE_META[t].bg : 'var(--line-2)'}`, background: on ? TYPE_META[t].tint : '#fff', cursor: 'pointer', textAlign: 'left', font: '400 16px var(--body)', color: 'var(--ink)' }}>
                    <TypeIcon kind={t} size={42} /><span><strong style={{ display: 'block', fontSize: 18 }}>{TYPE_META[t].short}</strong><span className="muted">{TYPE_META[t].blurb}</span></span>
                  </button>) })}
              </div>
            </div>
          )}
          {step === 4 && (
            <div className="stack gap-16"><h1 className="h1">How often?</h1>
              <div className="row gap-12">
                <Choice on={freq === 'weekly'} onClick={() => { setFreq('weekly'); if (radius < 2) setRadius(10) }} title="Every week" text="A short email every Sunday" />
                <Choice on={freq === 'monthly'} onClick={() => { setFreq('monthly'); if (radius < 2) setRadius(10) }} title="Every month" text="One longer email on the first Sunday" />
                <Choice on={freq === 'daily'} onClick={() => { setFreq('daily'); if (radius > 2) setRadius(1) }} title="Street alerts" text="An email only on days something new turns up near you: planning, roadworks and events" />
              </div>
              <div className="field" style={{ maxWidth: 420 }}>
                <label htmlFor="radius">{freq === 'daily' ? 'How close to your postcode?' : 'Planning and roadworks within'}</label>
                <select id="radius" className="select" value={radius} onChange={(e) => setRadius(+e.target.value)}>
                  {RADII.map(([km, label]) => <option key={km} value={km}>{label}</option>)}
                </select>
              </div>
            </div>
          )}
          {step === 5 && (
            <div className="stack gap-16"><h1 className="h1">Where should we send it?</h1>
              {LIVE ? (
                <div className="field"><label htmlFor="em">Your email address</label><input id="em" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && next()} /></div>
              ) : (
                <div className="field"><label htmlFor="em">Your email address</label><input id="em" className="input" type="email" disabled placeholder="you@example.com" aria-describedby="em-demo" /><p id="em-demo" className="muted small">In the preview you don’t need to type anything here. Press Continue.</p></div>
              )}
              <p className="muted">We only use it to send you this email. Every one has a link to change or stop it.</p>
            </div>
          )}
          {step === 6 && (
            <div className="stack gap-16"><h1 className="h1">Who is it for?</h1>
              <div className="row gap-12"><Choice on={LIVE && plan === 'free'} disabled={!LIVE} onClick={() => setPlan('free')} title="Just me" text="Free, always" /><Choice on={LIVE && plan === 'org'} disabled={!LIVE} onClick={() => setPlan('org')} title="An organisation" text="Several areas, saved searches and exports" /></div>
              {!LIVE && <p className="muted">Signing up isn’t open yet, but you can see the email you’d get.</p>}
            </div>
          )}
          {step === 7 && (
            <div className="stack gap-16" style={{ alignItems: 'flex-start' }}>
              <svg aria-hidden="true" width="84" height="84" viewBox="0 0 84 84"><path d="M44 3c17 .6 33 10 36 28 2.6 16-3.4 26-12 37-9 11-24 16-38 12C15 76 4 63 3 46 2 29 10 18 21 10.5 28 5.6 35 2.7 44 3z" fill="#17805A" /><path d="M26 43l11 11 21-23" fill="none" stroke="#fff" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" /></svg>
              <h1 className="h1">Nearly there</h1><p className="lede">{done || 'Check your inbox to confirm your subscription.'}</p>
              <SampleBox postcode={area!.postcode} defaultEmail={email} types={[...types]} />
            </div>
          )}
          {err && <p role="alert" className="err">{err}</p>}
          {step <= total && (
            <div className="row gap-12">
              <button type="button" className="btn blue" onClick={next} disabled={busy} style={{ minHeight: 58, minWidth: 180, fontSize: 19 }}>{busy ? 'One moment…' : step === total ? (LIVE ? 'Sign me up' : 'Send me a test email') : 'Continue'}</button>
              {step > 1 && <button type="button" className="btn ghost" onClick={() => setStep(step - 1)} style={{ minHeight: 58 }}>Back</button>}
            </div>
          )}
        </div>
      </section>
    </Page>
  )
}

function Choice({ on, onClick, title, text, disabled = false }: { on: boolean; onClick: () => void; title: string; text: string; disabled?: boolean }) {
  return (
    <button type="button" aria-pressed={on} disabled={disabled} aria-disabled={disabled || undefined} onClick={onClick} style={{ textAlign: 'left', padding: 22, borderRadius: 20, border: `2px solid ${on ? 'var(--blue)' : 'var(--line-2)'}`, background: disabled ? '#F1F3F1' : on ? 'var(--blue-tint)' : '#fff', cursor: disabled ? 'not-allowed' : 'pointer', font: '400 18px var(--body)', color: disabled ? 'var(--muted, #6B7280)' : 'var(--ink)', flex: '1 1 240px', opacity: disabled ? 0.75 : 1 }}>
      <strong style={{ display: 'block', fontSize: 20 }}>{title}{disabled && <span className="soon-tag">Coming soon</span>}</strong>{text}
    </button>
  )
}

/** "Send me a sample" form, used after sign-up and on the email preview page. */
export function SampleBox({ postcode, defaultEmail = '', types }: { postcode: string; defaultEmail?: string; types?: string[] }) {
  const [email, setEmail] = useState(defaultEmail)
  const [state, setState] = useState<{ busy?: boolean; ok?: string; err?: string }>({})
  const onEmailPage = useLocation().pathname.startsWith('/email')
  if (!LIVE) return (
    <div className="card stack gap-8" style={{ background: '#FDF0D0', borderColor: '#F3DDA0' }}>
      <strong>Sending isn’t switched on yet.</strong>
      {onEmailPage
        ? <p className="small">This is this week’s email for your council, shown in your browser exactly as it would arrive.</p>
        : <p className="small"><Link to={`/email?postcode=${encodeURIComponent(postcode)}`}>See this week’s email for {postcode}</Link> in your browser instead.</p>}
    </div>
  )
  return (
    <form className="card stack gap-12" style={{ width: '100%' }} onSubmit={async (e) => {
      e.preventDefault()
      if (!EMAIL_RE.test(email)) return setState({ err: 'That email address doesn’t look quite right.' })
      setState({ busy: true })
      try { const r = await sendSample({ email, postcode, types }); setState({ ok: r.message }) } catch (er: any) { setState({ err: er.message }) }
    }}>
      <strong style={{ fontSize: 19 }}>Want to see one now?</strong>
      <p className="muted small">We’ll send this week’s email for {postcode} straight away. It won’t sign you up to anything.</p>
      <div className="row gap-8">
        <label htmlFor="sample-em" className="sr-only">Email address</label>
        <input id="sample-em" className="input" type="email" autoComplete="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} style={{ flex: '1 1 240px', minHeight: 52 }} />
        <button type="submit" className="btn" disabled={state.busy}>{state.busy ? 'Sending…' : 'Send me a sample'}</button>
      </div>
      {state.ok && <p role="status" style={{ color: 'var(--green)', fontWeight: 700 }}>{state.ok}</p>}
      {state.err && <p role="alert" className="err">{state.err}</p>}
    </form>
  )
}
