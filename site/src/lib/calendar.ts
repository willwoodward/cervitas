import type { Item } from './types'

/** Calendar entries for a notice, made in the browser (nothing is sent anywhere).
 *  - Deadlines (consultations, funding): an all-day entry on the closing day, with a reminder 3 days before.
 *  - Meetings and events: a timed entry (an hour if no end time is given). */

const esc = (s: string) => s.replace(/\\/g, '\\\\').replace(/\n/g, '\\n').replace(/([,;])/g, '\\$1')
const utc = (d: Date) => d.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '')
const day = (d: Date) => {
  // The local calendar day, not the UTC one (a 23:59 deadline must stay on its own day).
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}`
}
// RFC 5545: lines over 75 octets are folded with CRLF + space.
const fold = (line: string) => {
  const out: string[] = []
  let cur = ''
  for (const ch of line) {
    if (new TextEncoder().encode(cur + ch).length > 74) { out.push(cur); cur = ' ' + ch } else cur += ch
  }
  return [...out, cur].join('\r\n')
}

export type CalEntry = { title: string; start: Date; end: Date; allDay: boolean; details: string; url: string; alarmDays?: number }

export function calEntry(i: Item): CalEntry | null {
  const url = i.url
  if (i.closes_at && (i.type === 'consultation' || i.type === 'funding')) {
    const start = new Date(i.closes_at)
    if (Number.isNaN(+start)) return null
    const end = new Date(start); end.setDate(end.getDate() + 1)
    const verb = i.type === 'funding' ? 'apply' : 'respond'
    return { title: `Last day to ${verb}: ${i.title}`, start, end, allDay: true, details: `Closes ${start.toLocaleString('en-GB', { dateStyle: 'full', timeStyle: 'short' })}.\n${url}`, url, alarmDays: 3 }
  }
  if (i.starts_at && (i.type === 'council_meeting' || i.type === 'event')) {
    const start = new Date(i.starts_at)
    if (Number.isNaN(+start)) return null
    const where = i.extra?.venue || i.location?.label || ''
    const details = `${where ? where + '\n' : ''}${url}`
    const ends = i.ends_at ? new Date(i.ends_at) : null
    // Long-running things (exhibitions, seasons): a reminder on the last day rather than a months-long entry.
    if (ends && ends.getTime() - start.getTime() > 14 * 864e5) {
      const end = new Date(ends); end.setDate(end.getDate() + 1)
      return { title: `Last day to see: ${i.title}`, start: ends, end, allDay: true, details, url, alarmDays: 3 }
    }
    // Sources that only give a date (time 00:00) get an all-day entry rather than a midnight one.
    const noTime = /T00:00(:00)?(\.0+)?(Z|[+-]00:?00)?$/.test(i.starts_at)
    const multiDay = ends ? ends.getTime() - start.getTime() > 20 * 3600_000 : false
    if (noTime || multiDay) {
      const end = new Date(ends && multiDay ? ends : start); end.setDate(end.getDate() + 1)
      return { title: i.title, start, end, allDay: true, details, url }
    }
    return { title: i.title, start, end: ends || new Date(start.getTime() + 60 * 60_000), allDay: false, details, url }
  }
  return null
}

export function icsFile(i: Item, e: CalEntry): string {
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Cervitas NI//EN', 'CALSCALE:GREGORIAN', 'BEGIN:VEVENT',
    `UID:${i.id}@cervitas-ni`, `DTSTAMP:${utc(new Date())}`,
    e.allDay ? `DTSTART;VALUE=DATE:${day(e.start)}` : `DTSTART:${utc(e.start)}`,
    e.allDay ? `DTEND;VALUE=DATE:${day(e.end)}` : `DTEND:${utc(e.end)}`,
    `SUMMARY:${esc(e.title)}`, `DESCRIPTION:${esc(e.details)}`, `URL:${e.url}`]
  const where = i.extra?.venue || i.location?.label
  if (where && !e.alarmDays) lines.push(`LOCATION:${esc(String(where))}`)
  if (e.alarmDays) lines.push('BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${esc(e.title)}`, `TRIGGER:-P${e.alarmDays}D`, 'END:VALARM')
  lines.push('END:VEVENT', 'END:VCALENDAR')
  return lines.map(fold).join('\r\n') + '\r\n'
}

/** Download the .ics file (works with Apple Calendar, Outlook and Google Calendar's import). */
export function downloadIcs(i: Item, e: CalEntry) {
  const url = URL.createObjectURL(new Blob([icsFile(i, e)], { type: 'text/calendar;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url; a.download = `${i.id}.ics`
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

/** Google Calendar's "add event" link (opens Google only if the person clicks it). */
export function googleCalUrl(e: CalEntry) {
  const fmt = (d: Date) => (e.allDay ? day(d) : utc(d))
  const q = new URLSearchParams({ action: 'TEMPLATE', text: e.title, dates: `${fmt(e.start)}/${fmt(e.end)}`, details: e.details })
  return `https://calendar.google.com/calendar/render?${q}`
}

/** Whole days from today until a date (0 = today, negative = past), by local calendar day. */
export function daysUntil(iso: string, now = new Date()) {
  const d = new Date(iso)
  const a = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const b = new Date(d.getFullYear(), d.getMonth(), d.getDate())
  return Math.round((b.getTime() - a.getTime()) / 864e5)
}
