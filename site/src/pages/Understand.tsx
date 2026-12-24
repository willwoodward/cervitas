import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Page } from '../components/Layout'
import { useTitle } from '../components/ui'
import { rememberedArea } from '../lib/api'

const WHO: [string, string, string, string][] = [
  ['Bins', 'Your council', 'Councils collect rubbish and recycling, and run the recycling centres.', 'your local council or one of your councillors.'],
  ['Potholes and roads', 'Department for Infrastructure', 'Unlike the rest of the UK, councils here don’t look after roads. The department does.', 'the department, or your MLA.'],
  ['Schools', 'Department of Education', 'The department sets the rules. The Education Authority runs many day-to-day services, like school buses.', 'the school first, then the Education Authority or your MLA.'],
  ['Hospitals and GPs', 'Department of Health', 'Five health trusts run hospitals and care in each part of Northern Ireland.', 'your health trust, or your MLA.'],
  ['Planning', 'Your council', 'Councils decide most applications. The Department for Infrastructure decides the very big ones.', 'your council’s planning office or a councillor.'],
  ['Leisure centres', 'Your council', 'Councils run leisure centres, parks, play areas and many local events.', 'your local council.'],
  ['Social housing', 'Housing Executive', 'It manages applications for social homes and looks after many of them. It works with the Department for Communities.', 'the Housing Executive, or your MLA.'],
  ['Buses and trains', 'Translink', 'Translink runs the services. The Department for Infrastructure sets the overall plan and funding.', 'Translink, or your MLA.'],
  ['Farming', 'DAERA', 'The Department of Agriculture, Environment and Rural Affairs handles farm payments and rules.', 'DAERA, or your MLA.'],
  ['Policing', 'Police Service of Northern Ireland', 'The police make their own day-to-day decisions. The Policing Board checks how they are doing.', '101 if it’s not an emergency. Call 999 if it is.'],
  ['Water and sewers', 'NI Water', 'A company owned by the Department for Infrastructure.', 'NI Water, or your MLA.'],
  ['Passports', 'UK Government', 'Passports are handled for the whole UK from Westminster.', 'HM Passport Office, or your MP.'],
]

// [name, text, dots, radius, pitch, per row, colour]: sizes from the design.
const LEVELS: [string, string, number, number, number, number, string][] = [
  ['Westminster', 'The UK Parliament in London. Decides things like tax, benefits rules, passports and defence. You elect 1 MP.', 1, 28, 64, 1, '#1B3F8F'],
  ['Northern Ireland Assembly', 'Meets at Stormont. Makes laws on health, schools, roads and more. Has 90 members, called MLAs. You elect 5 of them.', 90, 6.5, 18, 30, '#2257D6'],
  ['Government departments', 'Each one runs a big public service, such as health or education. A minister is in charge of each.', 9, 15, 40, 9, '#0E7C85'],
  ['Councils', 'Look after local things: bins, leisure centres, parks and most planning decisions.', 11, 14, 40, 11, '#0E7C85'],
  ['Council voting areas (DEAs)', 'Each council is split into District Electoral Areas. You elect 5, 6 or 7 councillors for yours.', 80, 7, 20, 27, '#7446DB'],
  ['Wards', 'The smallest pieces. Each voting area is made up of a few wards.', 462, 4.4, 13, 42, '#7446DB'],
]

function Dots({ n, r, pitch, cols, colour }: { n: number; r: number; pitch: number; cols: number; colour: string }) {
  const rows = Math.ceil(n / cols), w = Math.min(n, cols) * pitch, h = rows * pitch
  let d = ''
  for (let k = 0; k < n; k++) {
    const cx = (k % cols) * pitch + pitch / 2, cy = Math.floor(k / cols) * pitch + pitch / 2
    d += `M${(cx - r).toFixed(1)} ${cy.toFixed(1)}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`
  }
  return (
    <svg className="cnt" role="img" aria-label={`${n} ${n === 1 ? 'dot' : 'dots'}`} width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{ flex: `0 1 ${w}px`, maxWidth: '100%', height: 'auto' }}>
      <path d={d} fill={colour} />
    </svg>
  )
}

const WORDS: [string, string][] = [
  ['Agenda', 'The list of things a meeting will talk about.'], ['Consultation', 'When a public body asks what you think before it decides.'],
  ['DEA', 'District Electoral Area. The part of a council you vote in.'], ['Executive', 'The ministers who run the government at Stormont.'],
  ['MLA', 'Member of the Legislative Assembly. You elect five.'], ['Minutes', 'The written record of what was said and decided at a meeting.'],
  ['Planning permission', 'Official approval to build something or change a building.'], ['Ward', 'A small area of streets or countryside, used for elections.'],
]

const H2: React.CSSProperties = { margin: 0, fontFamily: "'Bricolage Grotesque', Verdana, sans-serif", fontWeight: 700, fontSize: 'clamp(27px, 2.6vw, 36px)', lineHeight: 1.1, letterSpacing: '-0.025em' }
const SUMMARY: React.CSSProperties = { cursor: 'pointer', padding: '22px 24px', fontFamily: "'Bricolage Grotesque', Verdana, sans-serif", fontWeight: 700, fontSize: 23, lineHeight: 1.2 }
const CARD: React.CSSProperties = { background: '#FFFFFF', border: '1px solid #DDE1DC', borderRadius: 24 }

export default function Understand() {
  useTitle('Who does what in Northern Ireland')
  const [t, setT] = useState(0)
  const [turn, setTurn] = useState(0)
  const dots = useRef<HTMLOListElement>(null)
  useEffect(() => {
    // Watch each row (not the dots: they start fully clipped, which some browsers count as hidden).
    const els = [...(dots.current?.children || [])]
    const go = (row: Element) => row.querySelector('.cnt')?.classList.add('go')
    if (!('IntersectionObserver' in window)) { els.forEach(go); return }
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { go(e.target); io.unobserve(e.target) } }), { threshold: 0.3 })
    els.forEach((e) => io.observe(e))
    return () => io.disconnect()
  }, [])
  const answer = useRef<HTMLDivElement>(null)
  const pick = (i: number) => {
    if (i !== t) { setT(i); setTurn((n) => n + 1) }
    // Phones: the answer sits under the buttons, so bring it into view.
    const r = answer.current?.getBoundingClientRect()
    if (r && (r.top > innerHeight - 120 || r.bottom < 0)) answer.current!.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'nearest' })
  }
  const d = WHO[t]
  const council = rememberedArea()?.council
  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 80 }}>
        <div className="wrap stack" style={{ gap: 36 }}>
          <div className="stack gap-12"><h1 className="h1">Who does what?</h1><p className="lede" style={{ maxWidth: '40em' }}>Pick a problem and we’ll tell you who looks after it.</p></div>
          <div className="row" style={{ alignItems: 'stretch', gap: '24px 32px' }}>
            <div role="group" aria-label="Pick a problem" className="who-grid" style={{ flex: '1 1 560px', display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(176px, 100%), 1fr))', gap: 10, alignContent: 'start' }}>
              {WHO.map((w, i) => (
                <button key={w[0]} type="button" className="who-btn" onClick={() => pick(i)} aria-pressed={i === t}
                  style={{ minHeight: 78, padding: '12px 18px', borderRadius: 20, border: `2px solid ${i === t ? '#0F172A' : '#D5DAD6'}`, background: i === t ? '#F9CE70' : '#FFFFFF', color: '#0F172A', font: "700 19px/1.25 'Atkinson Hyperlegible Next', Verdana, sans-serif", textAlign: 'left', cursor: 'pointer' }}>
                  {w[0]}
                </button>
              ))}
            </div>
            <div ref={answer} role="status" className={turn ? (turn % 2 ? 'inX' : 'inY') : ''} key={turn}
              style={{ flex: '1 1 420px', boxSizing: 'border-box', padding: 36, borderRadius: 32, background: '#0F172A', color: '#FFFFFF', display: 'flex', flexDirection: 'column', gap: 14, minHeight: 340 }}>
              <p style={{ margin: 0, fontSize: 19, color: '#CBD5E1' }}><strong style={{ color: '#FFFFFF' }}>{d[0]}</strong>, looked after by</p>
              <p style={{ margin: 0, fontFamily: "'Bricolage Grotesque', Verdana, sans-serif", fontWeight: 700, fontSize: 42, lineHeight: 1.05, letterSpacing: '-0.03em', color: '#F9CE70' }}>{d[1]}</p>
              <p style={{ margin: 0, fontSize: 20 }}>{d[2]}</p>
              <p style={{ margin: 'auto 0 0', paddingTop: 18, borderTop: '1px solid #334155' }}>
                <strong>Who to contact:</strong> {d[3]}
                {d[1] === 'Your council' && <> <Link to={council ? `/councils/${council.slug}` : '/councils'} style={{ color: '#F9CE70', fontWeight: 700 }}>{council ? `Go to ${council.name}` : 'Find your council'}</Link></>}
              </p>
            </div>
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 72, paddingBottom: 72, background: '#EEF3EF' }}>
        <div className="wrap">
          <h2 style={{ ...H2, fontSize: 'clamp(32px, 3.6vw, 48px)' }}>From Westminster to your street</h2>
          <p className="lede" style={{ maxWidth: '40em', margin: '12px 0 32px' }}>Each dot is one body, one member or one area. The further down, the closer to home.</p>
          <ol ref={dots} style={{ margin: 0, padding: 0, listStyle: 'none' }}>
            {LEVELS.map(([name, text, n, r, pitch, cols, colour]) => (
              <li key={name} style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '14px 48px', padding: '26px 0', borderTop: '1px solid #C9D0CC' }}>
                <div style={{ flex: '1 1 380px' }}>
                  <h3 style={{ margin: 0, fontFamily: "'Bricolage Grotesque', Verdana, sans-serif", fontWeight: 700, fontSize: 26, lineHeight: 1.2, letterSpacing: '-0.015em' }}>{name}</h3>
                  <p style={{ margin: '6px 0 0', color: '#334155', maxWidth: '32em' }}>{text}</p>
                </div>
                <Dots n={n} r={r} pitch={pitch} cols={cols} colour={colour} />
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 88, paddingBottom: 104 }}>
        <div className="wrap row" style={{ gap: '64px 80px', alignItems: 'flex-start' }}>
          <div style={{ flex: '1 1 520px', minWidth: 0 }}>
            <h2 style={{ ...H2, paddingBottom: 12 }}>Words explained</h2>
            <dl style={{ margin: 0 }}>
              {WORDS.map(([w, m]) => (
                <div key={w} style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 24px', padding: '16px 0', borderBottom: '1px solid #D5DAD6' }}>
                  <dt style={{ flex: '0 0 190px', fontWeight: 700, fontSize: 19 }}>{w}</dt>
                  <dd style={{ flex: '1 1 260px', margin: 0 }}>{m}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div style={{ flex: '1 1 420px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 14 }}>
            <h2 style={{ ...H2, paddingBottom: 6 }}>Short reads</h2>
            <details open style={CARD}>
              <summary style={SUMMARY}>What is a consultation and why should I respond?</summary>
              <div style={{ padding: '0 24px 24px', display: 'flex', flexDirection: 'column', gap: 12 }}>
                <p>A consultation is a public body asking, “We’re thinking of doing this. What do you think?”</p>
                <p>Your reply is read and recorded. You don’t need to be an expert. Saying how a change would affect your day is exactly what they need to hear.</p>
                <p><Link to="/consultations">See what’s open now</Link></p>
              </div>
            </details>
            <details style={CARD}>
              <summary style={SUMMARY}>How do I comment on a planning application?</summary>
              <div style={{ padding: '0 24px 24px', display: 'flex', flexDirection: 'column', gap: 12 }}>
                <p>Find the application on the map, open it and follow the link to the official planning site. Say how it would affect you, for example light, noise, traffic or parking.</p>
                <p><Link to="/map?types=planning">Find planning applications near you</Link></p>
              </div>
            </details>
            <details style={CARD}>
              <summary style={SUMMARY}>Can I go to a council meeting?</summary>
              <div style={{ padding: '0 24px 24px', display: 'flex', flexDirection: 'column', gap: 12 }}>
                <p>Yes, most are open to everyone. You can sit and listen. If you want to speak, ask the council before the day.</p>
                <p><Link to="/councils">See your council’s meetings</Link></p>
              </div>
            </details>
          </div>
        </div>
      </section>
    </Page>
  )
}
