import { useAsync } from './ui'
import { BIN_DAY, getBinDays } from '../lib/api'
import { WEEKDAYS, estimate, everyText, schedule } from '../lib/bins'
import type { Area } from '../lib/types'

const fmt = (iso: string) => {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })
}

/** "Your bin day": the next collections estimated from the nearest sampled postcode, with the council's
 *  own lookup always one tap away. Falls back to just that link where we have no estimate. */
export function BinDays({ area }: { area: Area }) {
  const slug = area.council?.slug
  const link = slug ? BIN_DAY[slug] : undefined
  const data = useAsync(() => (slug ? getBinDays(slug) : Promise.resolve(null)), [slug])
  const est = data.data ? estimate(data.data, area.lat, area.lng, area.postcode) : null
  const check = link && (
    <a href={link} target="_blank" rel="noopener">Check your exact address with {area.council?.name}<span className="sr-only"> (opens the council’s website)</span> ↗</a>
  )
  if (!est) return check || <>—</>

  const weekdayOnly = est.bins.every((b) => !b.every && !b.dates.length)
  const days = schedule(est.bins)
  const round = est.bins.find((b) => b.url)?.url
  return (
    <div className="bin-days">
      {weekdayOnly ? (
        <p style={{ margin: 0 }}>Usually <strong>{WEEKDAYS[est.bins[0].weekday ?? 0]}</strong>{round && <> · <a href={round} target="_blank" rel="noopener">your round’s calendar ↗</a></>}</p>
      ) : (
        <ul className="bin-list">
          {days.map((d) => (
            <li key={d.date}>
              <span className="bin-date">{fmt(d.date)}</span>
              <span className="bin-chips">
                {d.bins.map((b) => (
                  <span key={b.name} className="bin-chip" title={everyText(b.every)}>
                    <span className="bin-dot" style={{ background: b.colour }} aria-hidden="true" />{b.name}
                  </span>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="bin-note">
        {est.exact ? `From the council’s lookup for ${est.postcode}. ` : `Estimated from your postcode area${est.sure ? '' : ', which is near a round boundary'}. `}
        {check}
      </p>
    </div>
  )
}
