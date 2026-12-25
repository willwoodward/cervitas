import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { TYPE_META, itemHref, present, type Pill as PillT } from '../lib/format'
import type { Item, ItemType } from '../lib/types'

export function TypeIcon({ kind, size = 48 }: { kind: ItemType; size?: number }) {
  const t = TYPE_META[kind] || TYPE_META.consultation
  const glyph = Math.round(size * 0.54)
  return (
    <span aria-hidden="true" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none', width: size, height: size, borderRadius: Math.round(size * 0.32), background: t.bg, color: t.fg }}>
      <svg width={glyph} height={glyph} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={t.path} /></svg>
    </span>
  )
}

export function Pill({ pill, style }: { pill: PillT | null; style?: CSSProperties }) {
  if (!pill) return null
  return <span className="pill" style={{ background: pill.bg, color: pill.fg, ...style }}>{pill.text}</span>
}

export function ItemRow({ item, sub, pill }: { item: Item; sub?: string; pill?: PillT | null }) {
  const p = present(item)
  const content = (
    <>
      <TypeIcon kind={item.type} size={46} />
      <span className="t"><strong className="clamp">{p.title}</strong><span className="muted clamp">{sub ?? p.sub}</span></span>
      <Pill pill={pill === undefined ? p.pill : pill} style={{ flex: 'none' }} />
    </>
  )
  return <Link className="irow" to={itemHref(item)}>{content}</Link>
}

export function RowSkeleton({ n = 3 }: { n?: number }) {
  return <>{Array.from({ length: n }, (_, i) => <div key={i} className="skeleton" style={{ height: 82 }} />)}</>
}

export function SectionHead({ title, href, more, children }: { title: string; href?: string; more?: string; children?: ReactNode }) {
  return (
    <div className="row" style={{ alignItems: 'center', justifyContent: 'space-between', gap: '8px 20px' }}>
      <h2 className="h3">{title}</h2>
      {children}
      {href && <Link to={href} style={{ display: 'flex', alignItems: 'center', minHeight: 44, fontWeight: 700 }}>{more || 'See all'}</Link>}
    </div>
  )
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | undefined; error: Error | undefined; loading: boolean } {
  const [state, set] = useState<{ data: T | undefined; error: Error | undefined; loading: boolean }>({ data: undefined, error: undefined, loading: true })
  useEffect(() => {
    let alive = true
    set((s) => ({ ...s, loading: true, error: undefined }))
    fn().then((data) => alive && set({ data, error: undefined, loading: false }), (error) => alive && set({ data: undefined, error, loading: false }))
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return state
}

export function useTitle(t: string) {
  useEffect(() => { document.title = t ? `${t} · Cervitas NI` : 'Cervitas NI: know what’s happening where you live' }, [t])
}

export function ErrorBox({ error }: { error: Error }) {
  return <div className="empty"><h2 className="h4">Something went wrong</h2><p className="muted" style={{ marginTop: 8 }}>{error.message}</p></div>
}

export function Avatar({ initials, colour, photo, size = 54 }: { initials: string; colour: string; photo?: string | null; size?: number }) {
  const [broken, setBroken] = useState(false)
  return (
    <span aria-hidden="true" style={{ flex: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', width: size, height: size, borderRadius: '50%', border: `4px solid ${colour}`, background: '#F1F4F2', fontWeight: 700, fontSize: 18, overflow: 'hidden' }}>
      {photo && !broken ? <img src={photo} alt="" loading="lazy" onError={() => setBroken(true)} style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center 20%' }} /> : initials}
    </span>
  )
}
