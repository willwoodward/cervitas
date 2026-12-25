import { Page } from '../components/Layout'
import { ErrorBox, useAsync, useTitle } from '../components/ui'
import { getSourceHealth } from '../lib/api'
import { ago } from '../lib/format'
import type { SourceHealth } from '../lib/types'

const LABEL: Record<SourceHealth['state'], [string, string]> = {
  ok: ['Working', '#1E7B4B'],
  new: ['New', '#475569'],
  warning: ['Last check had a problem', '#9A6700'],
  failing: ['Not working', '#A12A12'],
  unreachable: ['Not checked daily', '#475569'],
}

/** Source health: is each source still being read properly? Linked from About. */
export default function SourceStatus() {
  useTitle('Source status')
  const h = useAsync(getSourceHealth, [])
  const rows = [...(h.data || [])].sort((a, b) => order(a) - order(b) || a.name.localeCompare(b.name))
  const bad = rows.filter((r) => r.state === 'failing').length
  return (
    <Page>
      <section className="section" style={{ paddingTop: 40, paddingBottom: 96 }}>
        <div className="wrap stack gap-24" style={{ maxWidth: 900 }}>
          <div className="stack gap-12">
            <h1 className="h1">Source status</h1>
            <p className="lede">
              We check every source each day. If one stops working we fix it, but until then its notices may be out of date.
              {h.data && (bad ? ` ${bad} ${bad === 1 ? 'source needs' : 'sources need'} attention right now.` : ' Everything is working.')}
            </p>
          </div>
          {h.error && <ErrorBox error={h.error} />}
          {!h.data && !h.error && <div className="skeleton" style={{ height: 320, borderRadius: 20 }} />}
          {h.data && (
            <ul className="status-list" role="list">
              {rows.map((r) => {
                const [label, colour] = LABEL[r.state]
                return (
                  <li key={r.id}>
                    <span className="status-dot" style={{ background: colour }} aria-hidden="true" />
                    <span style={{ minWidth: 0, flex: 1 }}>
                      <strong>{r.name}</strong>
                      <span className="muted small" style={{ display: 'block' }}>
                        {label}
                        {r.last_count != null && r.last_ok ? ` · ${r.last_count.toLocaleString('en-GB')} found` : ''}
                        {r.last_run_at ? ` · checked ${ago(r.last_run_at)}` : ''}
                      </span>
                      {r.reason && r.state !== 'ok' && <span className="small" style={{ display: 'block', color: colour }}>{r.reason}</span>}
                    </span>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      </section>
    </Page>
  )
}

const order = (r: SourceHealth) => ({ failing: 0, warning: 1, new: 2, unreachable: 3, ok: 4 })[r.state]
