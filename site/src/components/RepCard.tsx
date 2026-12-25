import type { Person } from '../lib/types'
import { Avatar } from './ui'

/** A representative: photo or initials in their party colour, name, party, and (for councillors,
 *  where the council publishes them) Email and Call buttons. */
export function RepCard({ r, size = 54 }: { r: Person; size?: number }) {
  const tel = r.phone?.split('/')[0].replace(/[^\d+]/g, '')
  return (
    <div className="rep-card">
      <Avatar initials={r.initials} colour={r.party_colour} photo={r.photo_url} size={size} />
      <span style={{ lineHeight: 1.3, minWidth: 0, flex: 1 }}>
        {r.url
          ? <a href={r.url} target="_blank" rel="noopener" className="rep-name">{r.name}</a>
          : <strong className="rep-name">{r.name}</strong>}
        <span className="muted" style={{ display: 'block', fontSize: 16 }}>{[r.party, r.role === 'Councillor' ? null : r.area].filter(Boolean).join(' · ')}</span>
        {(r.email || tel) && (
          <span className="rep-contact">
            {r.email && <a href={`mailto:${r.email}`}>Email<span className="sr-only"> {r.name}</span></a>}
            {tel && <a href={`tel:${tel}`}>Call<span className="sr-only"> {r.name} on {r.phone}</span></a>}
          </span>
        )}
      </span>
    </div>
  )
}
