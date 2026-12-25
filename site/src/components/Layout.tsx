import { arrivedByTransition } from '../lib/transition'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'

// Ported from the Claude Design boards Header.dc.html and Footer.dc.html.

const LINKS: [string, string][] = [
  ['/area', 'Your area'], ['/consultations', 'Consultations'], ['/funding', 'Funding'], ['/events', 'Events'],
  ['/map', 'Map'], ['/councils', 'Councils'], ['/understand', 'Understand'],
]

export function Logo({ size = 38 }: { size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 40 40">
      <path d="M21 1.5c8 .3 16 5 17.3 13.2 1.2 7.6-1.6 12.4-5.6 17.5-4.2 5.3-11.2 7.6-18 5.8C7.6 36.1 1.9 30 1.5 21.8 1.1 13.9 5 8.6 10.3 5 13.6 2.7 17 1.3 21 1.5z" fill="#2257D6" />
      <path d="M27.5 14.5a9.3 9.3 0 1 0 0 11" fill="none" stroke="#FFFFFF" strokeWidth="4.4" strokeLinecap="round" />
      <circle cx="28.6" cy="20" r="2.9" fill="#F5B83D" />
    </svg>
  )
}

function useNarrow(ref: React.RefObject<HTMLElement | null>, below = 1080) {
  const [narrow, setNarrow] = useState(() => typeof window !== 'undefined' && window.innerWidth < below)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const fit = () => setNarrow(el.offsetWidth > 0 && el.offsetWidth < below)
    fit()
    const ro = new ResizeObserver(fit)
    ro.observe(el)
    return () => ro.disconnect()
  }, [ref, below])
  return narrow
}

export function Header() {
  const ref = useRef<HTMLElement>(null)
  const narrow = useNarrow(ref)
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  const [lastPath, setLastPath] = useState(pathname)
  if (lastPath !== pathname) { setLastPath(pathname); setOpen(false) }
  const links = LINKS.map(([to, label]) => {
    const on = pathname === to || pathname.startsWith(to + '/')
    return { to, label, current: on ? ('page' as const) : undefined, color: on ? '#1B45AD' : '#0F172A', bg: on ? '#E3ECFD' : 'transparent' }
  })
  return (
    <header ref={ref} style={{ viewTransitionName: 'site-header', position: 'relative', zIndex: 20, boxSizing: 'border-box', width: '100%', padding: '20px clamp(16px, 4vw, 56px)', color: '#0F172A' }}>
      <div style={{ maxWidth: 1328, margin: '0 auto', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 20 }}>
        <Link to="/" aria-label="Cervitas NI home" style={{ display: 'flex', alignItems: 'center', gap: 11, minHeight: 48, color: '#0F172A', textDecoration: 'none', fontFamily: 'var(--display)', fontSize: 23, fontWeight: 700, letterSpacing: '-0.02em', whiteSpace: 'nowrap' }}>
          <Logo /><span>Cervitas NI</span>
        </Link>
        {!narrow && (
          <>
            <nav aria-label="Main" style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
              {links.map((l) => (
                <Link key={l.to} to={l.to} aria-current={l.current} className="nav-link" style={{ display: 'flex', alignItems: 'center', minHeight: 44, padding: '0 14px', borderRadius: 999, fontSize: 17, fontWeight: 600, textDecoration: 'none', whiteSpace: 'nowrap', color: l.color, background: l.bg }}>{l.label}</Link>
              ))}
            </nav>
            <Link to="/subscribe" className="btn-dark" style={{ display: 'flex', alignItems: 'center', minHeight: 48, padding: '0 22px', borderRadius: 999, background: '#0F172A', color: '#FFFFFF', fontSize: 17, fontWeight: 600, textDecoration: 'none', whiteSpace: 'nowrap' }}>Get the weekly email</Link>
          </>
        )}
        {narrow && (
          <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} style={{ minHeight: 48, padding: '0 18px', border: '1px solid #CBD2D9', borderRadius: 999, background: '#FFFFFF', color: '#0F172A', font: '600 17px var(--body)', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 9 }}>
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
              <path d={open ? 'M4 4l10 10M14 4L4 14' : 'M2 5h14M2 9h14M2 13h14'} />
            </svg>
            {open ? 'Close' : 'Menu'}
          </button>
        )}
      </div>
      {narrow && open && (
        <nav aria-label="Main" className="menu-pop" style={{ position: 'absolute', left: 16, right: 16, top: 80, padding: 12, borderRadius: 22, background: '#FFFFFF', border: '1px solid #E4E6E1', boxShadow: '0 24px 60px rgba(15,23,42,.16)', display: 'flex', flexDirection: 'column', gap: 4 }}>
          {links.map((l) => (
            <Link key={l.to} to={l.to} aria-current={l.current} style={{ display: 'flex', alignItems: 'center', minHeight: 52, padding: '0 16px', borderRadius: 14, fontSize: 19, fontWeight: 600, textDecoration: 'none', color: l.color, background: l.bg }}>{l.label}</Link>
          ))}
          <Link to="/subscribe" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: 54, borderRadius: 14, background: '#0F172A', color: '#FFFFFF', fontSize: 19, fontWeight: 600, textDecoration: 'none' }}>Get the weekly email</Link>
        </nav>
      )}
    </header>
  )
}

const WAVES: [string, string][] = [
  ['#C9DBFA', 'M0 111L0 27.8L12 26.2L24 24.8L36 23.5L48 22.5L60 21.6L72 21.0L84 20.5L96 20.3L108 20.3L120 20.4L132 20.8L144 21.2L156 21.9L168 22.6L180 23.5L192 24.5L204 25.5L216 26.5L228 27.6L240 28.6L252 29.6L264 30.6L276 31.5L288 32.3L300 33.1L312 33.7L324 34.2L336 34.6L348 34.9L360 35.1L372 35.1L384 35.1L396 34.9L408 34.7L420 34.4L432 34.1L444 33.7L456 33.4L468 33.0L480 32.7L492 32.4L504 32.2L516 32.1L528 32.1L540 32.2L552 32.5L564 32.9L576 33.5L588 34.2L600 35.1L612 36.1L624 37.4L636 38.7L648 40.2L660 41.9L672 43.6L684 45.5L696 47.4L708 49.4L720 51.4L732 53.4L744 55.4L756 57.3L768 59.1L780 60.9L792 62.5L804 64.0L816 65.3L828 66.4L840 67.3L852 68.1L864 68.6L876 68.8L888 68.9L900 68.7L912 68.3L924 67.6L936 66.8L948 65.8L960 64.6L972 63.2L984 61.7L996 60.1L1008 58.4L1020 56.7L1032 54.9L1044 53.1L1056 51.3L1068 49.6L1080 47.9L1092 46.3L1104 44.8L1116 43.4L1128 42.1L1140 41.0L1152 40.0L1164 39.1L1176 38.4L1188 37.9L1200 37.5L1212 37.2L1224 37.1L1236 37.0L1248 37.1L1260 37.2L1272 37.4L1284 37.6L1296 37.9L1308 38.1L1320 38.3L1332 38.5L1344 38.6L1356 38.7L1368 38.6L1380 38.5L1392 38.2L1404 37.8L1416 37.3L1428 36.7L1440 35.9L1440 111Z'],
  ['#7BA3EC', 'M0 111L0 59.0L12 59.2L24 59.4L36 59.4L48 59.4L60 59.2L72 59.0L84 58.8L96 58.5L108 58.1L120 57.8L132 57.5L144 57.2L156 56.9L168 56.7L180 56.6L192 56.6L204 56.7L216 56.9L228 57.3L240 57.8L252 58.4L264 59.2L276 60.1L288 61.2L300 62.4L312 63.7L324 65.1L336 66.6L348 68.2L360 69.8L372 71.5L384 73.2L396 74.9L408 76.5L420 78.1L432 79.6L444 81.1L456 82.4L468 83.6L480 84.6L492 85.4L504 86.1L516 86.6L528 86.9L540 87.0L552 86.9L564 86.6L576 86.1L588 85.4L600 84.5L612 83.5L624 82.3L636 81.0L648 79.6L660 78.1L672 76.6L684 75.0L696 73.4L708 71.8L720 70.2L732 68.6L744 67.1L756 65.7L768 64.4L780 63.2L792 62.2L804 61.2L816 60.4L828 59.7L840 59.2L852 58.8L864 58.5L876 58.4L888 58.3L900 58.4L912 58.5L924 58.7L936 59.0L948 59.3L960 59.6L972 59.9L984 60.1L996 60.4L1008 60.5L1020 60.6L1032 60.6L1044 60.6L1056 60.4L1068 60.1L1080 59.7L1092 59.2L1104 58.6L1116 57.9L1128 57.0L1140 56.1L1152 55.2L1164 54.1L1176 53.0L1188 51.9L1200 50.8L1212 49.7L1224 48.6L1236 47.6L1248 46.7L1260 45.9L1272 45.2L1284 44.6L1296 44.1L1308 43.9L1320 43.8L1332 43.8L1344 44.1L1356 44.6L1368 45.2L1380 46.0L1392 47.0L1404 48.2L1416 49.6L1428 51.0L1440 52.7L1440 111Z'],
  ['#2257D6', 'M0 111L0 97.0L12 98.1L24 99.1L36 100.0L48 100.8L60 101.5L72 102.1L84 102.5L96 102.8L108 103.0L120 103.0L132 102.8L144 102.5L156 102.1L168 101.5L180 100.8L192 100.0L204 99.1L216 98.0L228 96.9L240 95.8L252 94.6L264 93.3L276 92.1L288 90.8L300 89.6L312 88.4L324 87.3L336 86.2L348 85.2L360 84.3L372 83.5L384 82.8L396 82.2L408 81.7L420 81.3L432 81.0L444 80.8L456 80.7L468 80.7L480 80.8L492 80.9L504 81.1L516 81.3L528 81.5L540 81.8L552 82.0L564 82.3L576 82.5L588 82.7L600 82.8L612 82.9L624 82.9L636 82.8L648 82.6L660 82.4L672 82.1L684 81.7L696 81.2L708 80.6L720 80.0L732 79.4L744 78.6L756 77.9L768 77.1L780 76.4L792 75.6L804 74.9L816 74.2L828 73.5L840 73.0L852 72.5L864 72.1L876 71.8L888 71.7L900 71.6L912 71.7L924 72.0L936 72.4L948 72.9L960 73.5L972 74.3L984 75.2L996 76.3L1008 77.4L1020 78.6L1032 79.9L1044 81.3L1056 82.7L1068 84.1L1080 85.6L1092 87.0L1104 88.5L1116 89.8L1128 91.2L1140 92.4L1152 93.6L1164 94.6L1176 95.6L1188 96.4L1200 97.1L1212 97.7L1224 98.2L1236 98.5L1248 98.7L1260 98.7L1272 98.7L1284 98.5L1296 98.2L1308 97.8L1320 97.4L1332 96.9L1344 96.3L1356 95.7L1368 95.1L1380 94.4L1392 93.8L1404 93.2L1416 92.7L1428 92.2L1440 91.7L1440 111Z'],
]

const FOOT_LINK = { padding: '10px 0', color: '#CBD5E1', textDecoration: 'none' } as const

export function Footer() {
  const waves = useRef<SVGSVGElement>(null)
  const [seen, setSeen] = useState(false)
  useEffect(() => {
    const el = waves.current
    if (!el || !window.IntersectionObserver) return
    const io = new IntersectionObserver((es) => setSeen(es[es.length - 1].isIntersecting), { threshold: 0.4 })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  const col = (label: string, links: [string, string][]) => (
    <nav aria-label={label} style={{ flex: '1 1 150px', display: 'flex', flexDirection: 'column' }}>
      <strong style={{ paddingBottom: 6 }}>{label}</strong>
      {links.map(([to, t]) => <Link key={to} to={to} className="foot-link" style={FOOT_LINK}>{t}</Link>)}
    </nav>
  )
  return (
    <footer style={{ position: 'relative', boxSizing: 'border-box', width: '100%', marginTop: 84, padding: '72px clamp(16px, 4vw, 56px) 40px', background: '#0F172A', color: '#FFFFFF', fontSize: 17, lineHeight: 1.5 }}>
      <div aria-hidden="true" style={{ position: 'absolute', left: 0, right: 0, bottom: 'calc(100% - 1px)', height: 84, overflow: 'hidden' }}>
        <svg ref={waves} className={seen ? 'sway' : ''} viewBox="0 0 1440 110" preserveAspectRatio="none" style={{ position: 'absolute', left: '50%', bottom: -1, width: '108%', minWidth: 1190, height: 84, transform: 'translateX(-50%)' }}>
          {WAVES.map(([fill, d]) => <path key={fill} d={d} fill={fill} />)}
          <path d="M0 110H1440V111H0Z" fill="#0F172A" />
        </svg>
      </div>
      <div style={{ maxWidth: 1328, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 56 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '36px clamp(16px, 4vw, 56px)' }}>
          <div style={{ flex: '2 1 320px', display: 'flex', flexDirection: 'column', gap: 14 }}>
            <p style={{ margin: 0, fontFamily: 'var(--display)', fontSize: 32, lineHeight: 1.15, fontWeight: 600, letterSpacing: '-0.02em', maxWidth: '15ch' }}>What is there to lose in helping others?</p>
            <p style={{ margin: 0, color: '#CBD5E1', maxWidth: '38ch' }}>Cervitas NI brings public notices from across Northern Ireland into one place.</p>
          </div>
          {col('Find things', [['/area', 'Your area'], ['/consultations', 'Consultations'], ['/funding', 'Funding'], ['/events', 'Events'], ['/map', 'Map'], ['/councils', 'All 11 councils']])}
          {col('Take part', [['/subscribe', 'Weekly email'], ['/email', 'See an example email'], ['/preferences', 'Change your email settings'], ['/events/new', 'Add an event'], ['/organisations', 'For organisations'], ['/report', 'Report a problem']])}
          {col('About', [['/understand', 'Who does what in NI'], ['/about', 'About and our sources'], ['/corrections', 'Corrections'], ['/status', 'Source status']])}
        </div>
        <p style={{ margin: 0, paddingTop: 24, borderTop: '1px solid #334155', color: '#CBD5E1', fontSize: 16 }}>
          Cervitas NI is independent. We are not part of any council, department or political party. Contains public sector information licensed under the Open Government Licence v3.0, and OSNI boundary data © Crown copyright.
        </p>
      </div>
    </footer>
  )
}

/** Page shell: the 6px blue bar, header, main and footer, on the #FAFAF7 page. */
export function Page({ children, footer = true }: { children: ReactNode; footer?: boolean }) {
  return (
    <div style={{ position: 'relative', overflow: 'hidden', minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <div aria-hidden="true" style={{ viewTransitionName: 'site-band', position: 'absolute', left: 0, top: 0, width: '100%', height: 6, background: '#2257D6' }} />
      <Header />
      <main id="main" className={arrivedByTransition() ? undefined : 'page-in'} style={{ flex: 1 }}>{children}</main>
      {footer && <Footer />}
    </div>
  )
}
