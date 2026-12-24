import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Page } from '../components/Layout'
import { useAsync, useTitle } from '../components/ui'
import { LIVE, emailPreviewUrl, getCouncils, rememberedArea } from '../lib/api'
import { SampleBox } from './Subscribe'

const SAMPLE: Record<string, string> = {
  'antrim-newtownabbey': 'BT36 5DZ', 'ards-north-down': 'BT20 4BT', 'armagh-banbridge-craigavon': 'BT61 7DY', belfast: 'BT1 5GS',
  'causeway-coast-glens': 'BT52 1EY', 'derry-strabane': 'BT48 6DQ', 'fermanagh-omagh': 'BT74 7BA', 'lisburn-castlereagh': 'BT28 1XP',
  'mid-east-antrim': 'BT42 1AA', 'mid-ulster': 'BT80 8DT', 'newry-mourne-down': 'BT34 1DQ',
}

export default function EmailPreview() {
  useTitle('The weekly email')
  const [p, setP] = useSearchParams()
  const remembered = rememberedArea()
  const councils = useAsync(getCouncils, [])
  const council = p.get('council') || remembered?.council?.slug || 'belfast'
  const postcode = LIVE ? p.get('postcode') || remembered?.postcode || SAMPLE[council] : SAMPLE[council]
  const [h, setH] = useState(1600)
  const src = emailPreviewUrl(council, postcode)
  return (
    <Page>
      <section className="section" style={{ paddingTop: 32, paddingBottom: 104 }}>
        <div className="wrap row" style={{ gap: '32px 56px', alignItems: 'flex-start' }}>
          <div className="stack gap-16" style={{ flex: '1 1 360px', position: 'sticky', top: 20 }}>
            <h1 className="h1">The weekly email</h1>
            <p className="lede">This is what lands in your inbox every Sunday: the real notices for this week, sorted by what’s near you.</p>
            <div className="field"><label htmlFor="ec">Show the email for</label>
              <select id="ec" className="select" value={council} onChange={(e) => setP({ council: e.target.value })}>
                {(councils.data || []).map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
              </select></div>
            <SampleBox postcode={postcode} />
          </div>
          <div style={{ flex: '1 1 680px', minWidth: 0, borderRadius: 28, overflow: 'hidden', border: '1px solid var(--line)', background: '#EEF1EC' }}>
            <iframe key={src} title="Preview of the weekly email" src={src} style={{ width: '100%', height: h, border: 0, display: 'block' }}
              onLoad={(e) => { try { const d = (e.target as HTMLIFrameElement).contentDocument; if (d) setH(d.documentElement.scrollHeight + 20) } catch { /* cross-origin */ } }} />
          </div>
        </div>
      </section>
    </Page>
  )
}
