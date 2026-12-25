import type { Item, ItemType } from './types'

export const TYPE_META: Record<ItemType, { label: string; plural: string; short: string; bg: string; fg: string; tint: string; path: string; blurb: string }> = {
  consultation: { label: 'Consultation', plural: 'Consultations', short: 'Have your say', bg: '#2257D6', fg: '#FFFFFF', tint: '#E3ECFD',
    path: 'M4 5h16v11H9.5L5 20v-4H4z M8 9h8 M8 12.5h5', blurb: 'Public bodies asking what you think' },
  planning: { label: 'Planning application', plural: 'Planning', short: 'Planning', bg: '#17805A', fg: '#FFFFFF', tint: '#DCF2E8',
    path: 'M5 20V9.5L12 4l7 5.5V20 M9.5 20v-6h5v6 M2.5 20h19', blurb: 'New buildings near you' },
  roadworks: { label: 'Roadworks', plural: 'Roadworks', short: 'Roadworks', bg: '#F5B83D', fg: '#3D2600', tint: '#FDF0D0',
    path: 'M10.3 4h3.4L18.5 19h-13z M8.6 10h6.8 M7 14.5h10 M3 19.5h18', blurb: 'Closures, diversions and delays' },
  policing: { label: 'Policing & safety', plural: 'Policing & safety', short: 'Policing & safety', bg: '#3B3A8F', fg: '#FFFFFF', tint: '#E5E5F6',
    path: 'M12 3l8 3v6c0 5-3.5 7.8-8 9.3C7.5 19.8 4 17 4 12V6z M8.8 12l2.3 2.3L15.3 10', blurb: 'Appeals and safety advice' },
  council_meeting: { label: 'Council meeting', plural: 'Council meetings', short: 'Council meetings', bg: '#7446DB', fg: '#FFFFFF', tint: '#EDE6FC',
    path: 'M3 9l9-5.5L21 9z M5.5 9v8 M10 9v8 M14 9v8 M18.5 9v8 M3 20h18', blurb: 'What’s being decided, and when' },
  event: { label: 'Event', plural: 'Events', short: 'Events', bg: '#C94A2A', fg: '#FFFFFF', tint: '#FCE5DD',
    path: 'M4 6h16v14H4z M4 10.5h16 M8 3v4 M16 3v4 M9 15.2h6', blurb: 'Coffee mornings to fun days' },
  funding: { label: 'Funding', plural: 'Funding', short: 'Funding', bg: '#0E7C85', fg: '#FFFFFF', tint: '#D9F0F1',
    path: 'M16.8 7.8A4 4 0 0 0 9.2 9v5.5c0 2.2-1 3.9-2.7 4.5H17.3 M6.5 13H14', blurb: 'Grants for people and groups' },
}

const MON = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const DAY = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

const d = (iso: string) => new Date(iso)
export const hasTime = (iso: string) => {
  const x = d(iso)
  // stored as UTC; meetings at midnight UTC carry no time
  return !(x.getUTCHours() === 0 && x.getUTCMinutes() === 0) && !(x.getUTCHours() === 23 && x.getUTCMinutes() === 59)
}
export function time(iso: string) {
  const x = d(iso)
  const h = x.getHours(), m = x.getMinutes()
  return `${((h + 11) % 12) + 1}${m ? '.' + String(m).padStart(2, '0') : ''}${h < 12 ? 'am' : 'pm'}`
}
export function date(iso: string | null | undefined, opts: { weekday?: boolean; year?: boolean; time?: boolean } = {}) {
  if (!iso) return ''
  const x = d(iso)
  const thisYear = x.getFullYear() === new Date().getFullYear()
  let s = `${opts.weekday ? DAY[x.getDay()] + ' ' : ''}${x.getDate()} ${MON[x.getMonth()]}`
  if (opts.year || (opts.year === undefined && !thisYear)) s += ` ${x.getFullYear()}`
  if (opts.time && hasTime(iso)) s += `, ${time(iso)}`
  return s
}
export function dateRange(a: string | null, b: string | null) {
  if (!a && !b) return ''
  if (!b || !a) return date(a || b)
  const x = d(a), y = d(b)
  if (x.toDateString() === y.toDateString()) return date(a)
  if (x.getMonth() === y.getMonth() && x.getFullYear() === y.getFullYear()) return `${x.getDate()} to ${date(b)}`
  return `${date(a)} to ${date(b)}`
}
export const daysUntil = (iso: string) => {
  const t = new Date(); t.setHours(0, 0, 0, 0)
  const x = d(iso); x.setHours(0, 0, 0, 0)
  return Math.round((x.getTime() - t.getTime()) / 864e5)
}
export function ago(iso: string | null | undefined) {
  if (!iso) return ''
  const mins = Math.round((Date.now() - d(iso).getTime()) / 60000)
  if (mins < 2) return 'just now'
  if (mins < 60) return `${mins} minutes ago`
  const h = Math.round(mins / 60)
  if (h < 24) return h === 1 ? '1 hour ago' : `${h} hours ago`
  const days = Math.round(h / 24)
  return days === 1 ? 'yesterday' : `${days} days ago`
}

export interface Pill { text: string; bg: string; fg: string }
const P = (text: string, bg = '#EEF1EE', fg = '#0F172A'): Pill => ({ text, bg, fg })

export function closesPill(iso: string | null): Pill | null {
  if (!iso) return null
  const n = daysUntil(iso)
  if (n < 0) return P('Closed', '#E8EBEA', '#475569')
  const t = n === 0 ? 'Closes today' : n === 1 ? 'Closes tomorrow' : n > 120 ? `Closes ${date(iso)}` : `Closes in ${n} days`
  return n <= 14 ? P(t, '#FBDDD2', '#8A2A10') : P(t, '#E3ECFD', '#1B45AD')
}

export const gbp = (n: number) => '£' + n.toLocaleString('en-GB')
export function amount(i: Item): string {
  const lo = i.extra?.amount_min as number | undefined, hi = i.extra?.amount_max as number | undefined
  if (lo && hi && lo !== hi) return `${gbp(lo)} to ${gbp(hi)}`
  if (hi) return lo === hi ? gbp(hi) : `Up to ${gbp(hi)}`
  return ''
}

export const isNew = (i: Item) => !!i.published_at && Date.now() - d(i.published_at).getTime() < 8 * 864e5

/** What an item row shows: title, subtitle and a pill, by type. */
export function present(i: Item): { title: string; sub: string; pill: Pill | null } {
  const ex = i.extra || {}
  const council = i.council?.name
  switch (i.type) {
    case 'consultation':
      return { title: i.title, sub: ex.body_name || i.source.name, pill: i.status === 'upcoming' ? P('Opens soon') : closesPill(i.closes_at) }
    case 'planning': {
      const pill = i.location?.approx && i.distance_km != null ? P(`${i.location.approx} area`) : i.distance_km != null ? P(`${i.distance_km < 1 ? i.distance_km.toFixed(1) : Math.round(i.distance_km * 10) / 10} km away`)
        : isNew(i) ? P('New', '#DCF2E8', '#0D5C40') : ex.decision ? P(ex.decision) : null
      // Once summarised, the title is a plain-English one (the official wording is kept in extra.source_title).
      return { title: ex.source_title ? i.title : ex.proposal || i.title, sub: [ex.address, ex.reference].filter(Boolean).join(' · ') || council || '', pill }
    }
    case 'roadworks':
      return {
        title: i.title,
        sub: ex.diversion ? `Diversion: ${String(ex.diversion).slice(0, 120)}` : ex.reason || ex.delay || i.source.name,
        pill: P(i.status === 'current' && i.ends_at ? `Until ${date(i.ends_at)}` : dateRange(i.starts_at, i.ends_at) || 'Now', '#FDF0D0', '#6B4100'),
      }
    case 'council_meeting':
      return {
        title: i.title.replace(/ meeting$/i, ''),
        sub: [council, i.location?.label, ex.agenda_url ? 'Agenda available' : ex.minutes_url ? 'Minutes available' : ''].filter(Boolean).join(' · '),
        pill: i.starts_at ? P(date(i.starts_at, { weekday: true, time: true }), '#EDE6FC', '#4B2A9E') : null,
      }
    case 'event':
      return {
        title: i.title,
        sub: [ex.venue || i.location?.label, ex.organiser === 'community' ? 'Added by a local group' : council].filter(Boolean).join(' · '),
        pill: i.status === 'current' ? P(i.ends_at ? `On until ${date(i.ends_at)}` : 'On now', '#FCE5DD', '#8A2A10') : i.starts_at ? P(date(i.starts_at, { weekday: true, time: true }), '#FCE5DD', '#8A2A10') : null,
      }
    case 'funding':
      return { title: i.title, sub: [amount(i), ex.funder || i.source.name].filter(Boolean).join(' · '), pill: closesPill(i.closes_at) || P('Open', '#D9F0F1', '#0A5F66') }
    default:
      return { title: i.title, sub: i.source.name, pill: i.published_at ? P(ago(i.published_at)) : null }
  }
}

export const itemHref = (i: Item) => `/item/${i.id}`
export const plural = (n: number, one: string, many = one + 's') => `${n.toLocaleString('en-GB')} ${n === 1 ? one : many}`
