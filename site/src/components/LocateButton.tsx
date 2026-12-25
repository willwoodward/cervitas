import { useState } from 'react'
import { postcodeNearMe } from '../lib/api'

/** "Use my location": finds the nearest postcode and hands it back. Errors are shown by the form. */
export function LocateButton({ onFound, onError }: { onFound: (pc: string) => void; onError: (msg: string) => void }) {
  const [busy, setBusy] = useState(false)
  return (
    <button type="button" className="locate-btn" disabled={busy} aria-busy={busy}
      onClick={async () => {
        setBusy(true); onError('')
        try { onFound(await postcodeNearMe()) } catch (e) { onError((e as Error).message) } finally { setBusy(false) }
      }}>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
        <circle cx="12" cy="12" r="7" /><circle cx="12" cy="12" r="2.5" fill="currentColor" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3" />
      </svg>
      {busy ? 'Finding you…' : 'Use my location'}
    </button>
  )
}
