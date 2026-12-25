import { Component, lazy, Suspense, useEffect, type ReactNode } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
import { Page } from './components/Layout'
import { warmData } from './lib/api'
import Home from './pages/Home'

const Area = lazy(() => import('./pages/Area'))
const MapPage = lazy(() => import('./pages/MapPage'))
const Consultations = lazy(() => import('./pages/Consultations'))
const ItemPage = lazy(() => import('./pages/ItemPage'))
const Funding = lazy(() => import('./pages/Funding'))
const Understand = lazy(() => import('./pages/Understand'))
const Subscribe = lazy(() => import('./pages/Subscribe'))
const EmailPreview = lazy(() => import('./pages/EmailPreview'))
const Councils = lazy(() => import('./pages/Councils').then((m) => ({ default: m.Councils })))
const Council = lazy(() => import('./pages/Councils').then((m) => ({ default: m.Council })))
const forms = () => import('./pages/Forms')
const Confirm = lazy(() => forms().then((m) => ({ default: m.Confirm })))
const Preferences = lazy(() => forms().then((m) => ({ default: m.Preferences })))
const SubmitEvent = lazy(() => forms().then((m) => ({ default: m.SubmitEvent })))
const Report = lazy(() => forms().then((m) => ({ default: m.Report })))
const info = () => import('./pages/Info')
const About = lazy(() => info().then((m) => ({ default: m.About })))
const Corrections = lazy(() => info().then((m) => ({ default: m.Corrections })))
const Organisations = lazy(() => info().then((m) => ({ default: m.Organisations })))
const Admin = lazy(() => info().then((m) => ({ default: m.Admin })))
const Events = lazy(() => import('./pages/Events'))
const SourceStatus = lazy(() => import('./pages/SourceStatus'))
const NotFound = lazy(() => info().then((m) => ({ default: m.NotFound })))

// Once the first page is up, fetch the code for the others in the background (each is small), so
// tapping a link swaps pages straight away instead of waiting on a download. The map library is
// big (and so is its data), so those are only fetched ahead on a decent connection without Data Saver.
function preload() {
  const conn = (navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } }).connection
  const pages: (() => Promise<unknown>)[] = [() => import('./pages/Area'), () => import('./pages/Consultations'), () => import('./pages/ItemPage'),
    () => import('./pages/Funding'), () => import('./pages/Councils'), () => import('./pages/Understand'),
    () => import('./pages/Subscribe'), info, forms]
  if (!conn?.saveData && (!conn?.effectiveType || conn.effectiveType === '4g')) {
    // The map: its data, its code and its worker, so opening it later is near-instant.
    pages.unshift(async () => warmData())
    pages.push(() => import('./pages/MapPage'), () => import('./lib/map').then((m) => m.warmMap()), () => import('./components/MiniMap'))
  }
  let i = 0
  const next = () => { if (i < pages.length) pages[i++]().catch(() => {}).finally(() => idle(next)) }
  idle(next)
}
const idle = (fn: () => void) => ('requestIdleCallback' in window ? requestIdleCallback(fn, { timeout: 2000 }) : setTimeout(fn, 200))

/** If a page crashes (say, an unexpected field in the data), show a message with the header, not a blank screen. */
class PageError extends Component<{ children: ReactNode; at: string }, { failed: boolean; at: string }> {
  state = { failed: false, at: this.props.at }
  static getDerivedStateFromError() { return { failed: true } }
  // Moving to another page clears the error.
  static getDerivedStateFromProps(props: { at: string }, state: { failed: boolean; at: string }) {
    return props.at !== state.at ? { failed: false, at: props.at } : null
  }
  render() {
    if (!this.state.failed) return this.props.children
    return (
      <Page>
        <section className="section"><div className="wrap narrow stack gap-16">
          <h1 className="h2">Sorry, this page didn’t load</h1>
          <p className="lede">Something in it tripped us up. Try again, or go back to the home page.</p>
          <div className="row gap-12"><button type="button" className="btn" onClick={() => location.reload()}>Try again</button><a className="btn ghost" href={import.meta.env.BASE_URL}>Home page</a></div>
        </div></section>
      </Page>
    )
  }
}

function Routed({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  return <PageError at={pathname}>{children}</PageError>
}

/** What shows while a page's code is still downloading (a direct visit): the header and a placeholder. */
function Loading() {
  return (
    <Page footer={false}>
      <section className="section" aria-busy="true" style={{ paddingTop: 32 }}>
        <div className="wrap stack gap-16">
          <div className="skeleton" style={{ height: 64, maxWidth: 520 }} />
          <div className="skeleton" style={{ height: 22, maxWidth: 680 }} />
          <div className="skeleton" style={{ height: 240, marginTop: 16 }} />
        </div>
      </section>
    </Page>
  )
}

function ScrollTop() {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return null
}

export default function App() {
  // Start only once this page has its own code and data (a few seconds after load, then at idle moments),
  // so background fetching never competes with what you're looking at.
  useEffect(() => {
    const start = () => setTimeout(preload, 3000)
    if (document.readyState === 'complete') start(); else addEventListener('load', start, { once: true })
  }, [])
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '')}>
      <ScrollTop />
      <a href="#main" className="sr-only">Skip to content</a>
      <Routed>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/area" element={<Area />} />
          <Route path="/map" element={<MapPage />} />
          <Route path="/consultations" element={<Consultations />} />
          <Route path="/item/:id" element={<ItemPage />} />
          <Route path="/funding" element={<Funding />} />
          <Route path="/councils" element={<Councils />} />
          <Route path="/councils/:slug" element={<Council />} />
          <Route path="/understand" element={<Understand />} />
          <Route path="/subscribe" element={<Subscribe />} />
          <Route path="/email" element={<EmailPreview />} />
          <Route path="/confirm" element={<Confirm />} />
          <Route path="/preferences" element={<Preferences />} />
          <Route path="/events" element={<Events />} />
          <Route path="/events/new" element={<SubmitEvent />} />
          <Route path="/report" element={<Report />} />
          <Route path="/about" element={<About />} />
          <Route path="/status" element={<SourceStatus />} />
          <Route path="/corrections" element={<Corrections />} />
          <Route path="/organisations" element={<Organisations />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
      </Routed>
    </BrowserRouter>
  )
}
