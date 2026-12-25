import { useState } from 'react'
import { calEntry, daysUntil, downloadIcs, googleCalUrl } from '../lib/calendar'
import { date } from '../lib/format'
import type { Item } from '../lib/types'

/** "Have your say": how long is left, how to take part, what makes a useful response, and a calendar
 *  reminder. Tailored to each kind of notice; the official page always has the final word. */

export function Countdown({ i }: { i: Item }) {
  const when = i.closes_at
  if (!when || (i.type !== 'consultation' && i.type !== 'funding')) return null
  if (i.status === 'upcoming') return null
  const n = daysUntil(when)
  const verb = i.type === 'funding' ? 'apply' : 'have your say'
  const tone = n < 0 ? 'closed' : n <= 3 ? 'urgent' : n <= 14 ? 'soon' : 'open'
  const text = n < 0 ? `This closed on ${date(when, { year: true })}.`
    : n === 0 ? `Closes today. Last chance to ${verb}.`
      : n === 1 ? `Closes tomorrow, ${date(when, { weekday: true })}.`
        : `Closes in ${n} days, on ${date(when, { weekday: true, year: n > 300 })}.`
  return <p className={`countdown countdown-${tone}`} role="status"><span aria-hidden="true" className="countdown-dot" />{text}</p>
}

type Guide = { heading: string; steps: React.ReactNode[]; tips?: string[]; tipsHeading?: string }

function guide(i: Item, official: string, host: string): Guide | null {
  const ex = i.extra || {}
  const email = typeof ex.respond_email === 'string' ? ex.respond_email : null
  switch (i.type) {
    case 'consultation':
      return {
        heading: 'How to have your say',
        steps: [
          <>Open the consultation on <a href={official} target="_blank" rel="noopener">{host}</a>{email ? <>, or email <a href={`mailto:${email}`}>{email}</a></> : null}.</>,
          'Read the questions. You don’t have to answer them all, just the ones you care about.',
          'Write in your own words. A few sentences is fine.',
          i.closes_at ? `Send it by ${date(i.closes_at, { weekday: true, year: true })}.` : 'Send it before the closing date on the official page.',
        ],
        tipsHeading: 'What makes a useful response',
        tips: [
          'Say who you are, for example a parent, a farmer, a carer or a local business.',
          'Explain how the proposal would affect you or people you know, with a real example if you can.',
          'Say what you agree with as well as what you would change.',
          'Group responses count: a community group or a few neighbours can respond together.',
        ],
      }
    case 'planning':
      return {
        heading: 'How to comment on this application',
        steps: [
          <>Open the application on the <a href={official} target="_blank" rel="noopener">NI planning portal</a>{ex.reference ? <> (reference <strong>{String(ex.reference)}</strong>)</> : null}.</>,
          'Choose “Make a comment”. You can support it, object to it, or just comment.',
          'Give your name and address. Anonymous comments aren’t considered, and comments are usually made public.',
          'You can also write to the council’s planning office, quoting the reference.',
        ],
        tipsHeading: 'What the council can take into account',
        tips: [
          'Things like loss of light or privacy, overlooking, noise, traffic, parking, road safety, flooding, trees and wildlife, and the look of the area.',
          'It usually can’t consider loss of a view, effects on property values, or private disputes such as boundaries.',
          'Comments are normally invited for 14 days after the application is advertised or neighbours are told. Later comments may still be considered until a decision is made, so don’t wait.',
        ],
      }
    case 'funding':
      return {
        heading: 'How to apply',
        steps: [
          <>Read the guidance on <a href={official} target="_blank" rel="noopener">{host}</a> to check your group is eligible.</>,
          'Note the deadline and any documents you need, such as a constitution, accounts or a bank statement.',
          'Talk to the funder if you’re not sure: most are happy to help before you apply.',
          i.closes_at ? `Apply by ${date(i.closes_at, { weekday: true, year: true })}.` : 'Apply on the funder’s site.',
        ],
      }
    case 'council_meeting':
      return {
        heading: 'How to take part',
        steps: [
          'Council meetings are usually open to the public, and many are streamed or recorded.',
          ex.agenda_url ? <>Read the <a href={String(ex.agenda_url)} target="_blank" rel="noopener">agenda</a> to see what will be discussed.</> : 'The agenda is published a few days before the meeting.',
          'To raise something, contact one of your councillors before the meeting.',
          'Some committees, such as planning, let members of the public ask to speak. Ask the council how.',
        ],
      }
    case 'roadworks':
      return {
        heading: 'Something wrong?',
        steps: [
          'Report problems with the roadworks, signs or diversion to the Department for Infrastructure on nidirect (“Report a road problem”).',
          'In an emergency, call 999.',
        ],
      }
    default:
      return null
  }
}

export function HaveYourSay({ i, official, host }: { i: Item; official: string; host: string }) {
  const g = guide(i, official, host)
  if (!g) return null
  return (
    <section className="stack gap-12 have-say" aria-labelledby="have-say">
      <h2 id="have-say" className="h3" style={{ fontSize: 28 }}>{g.heading}</h2>
      <Countdown i={i} />
      <ol className="have-say-steps">{g.steps.map((s, k) => <li key={k}>{s}</li>)}</ol>
      {g.tips && (
        <details className="have-say-tips">
          <summary>{g.tipsHeading}</summary>
          <ul>{g.tips.map((t) => <li key={t}>{t}</li>)}</ul>
        </details>
      )}
    </section>
  )
}

export function CalendarButtons({ i }: { i: Item }) {
  const e = calEntry(i)
  const [done, setDone] = useState(false)
  const [now] = useState(() => Date.now())
  if (!e || e.end.getTime() < now) return null
  const label = e.alarmDays ? 'Remind me before it closes' : 'Add to my calendar'
  return (
    <div className="stack gap-8">
      <button type="button" className="btn ghost" onClick={() => { downloadIcs(i, e); setDone(true) }}>{label}</button>
      <p className="muted small" style={{ margin: 0 }}>
        {done ? 'Open the downloaded file to add it to your calendar. ' : 'Works with Apple, Outlook and most calendars. '}
        <a href={googleCalUrl(e)} target="_blank" rel="noopener">Or add it to Google Calendar</a>.
      </p>
    </div>
  )
}
