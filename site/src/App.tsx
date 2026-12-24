import { lazy, Suspense, useEffect } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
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
const NotFound = lazy(() => info().then((m) => ({ default: m.NotFound })))

function ScrollTop() {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return null
}

export default function App() {
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '')}>
      <ScrollTop />
      <a href="#main" className="sr-only">Skip to content</a>
      <Suspense fallback={<div style={{ minHeight: '100vh' }} />}>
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
          <Route path="/events/new" element={<SubmitEvent />} />
          <Route path="/report" element={<Report />} />
          <Route path="/about" element={<About />} />
          <Route path="/corrections" element={<Corrections />} />
          <Route path="/organisations" element={<Organisations />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  )
}
