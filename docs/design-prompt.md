# Cervitas NI: frontend design brief (for Claude Design)

## What it is
Cervitas NI is a civic information service for Northern Ireland. It collects everything public bodies publish (government consultations, planning applications, roadworks, policing updates, council meetings, community events and funding) from dozens of scattered, clunky government websites, and shows it in one place, filtered to where you live. Tagline: **"Know what's happening where you live."** Secondary line: *"What is there to lose in helping others?"*

Audiences:
1. **Everyday citizens**, from people with a passing interest to people who are digitally disconnected. Many are older or not confident online. It must be easy to use: large readable type, plain English, no jargon, obvious next steps.
2. **Community organisations**, such as community groups, churches, charities, local party associations and councillors' offices. They need the Consultation Finder and Funding Finder as working tools: dense, filterable, quick to scan.

## Visual direction
- **Modern, minimalist, calm, trustworthy, with a "wow" moment.** Lots of white space and a clear hierarchy. It should feel like a well-designed modern product (Linear, Stripe, Arc, Monzo), not a government site.
- **Soft organic colour blobs and shapes** in the background: blurred gradient blobs that drift slowly behind the hero and section headers. The palette comes from the Northern Ireland landscape:
  - Lough blue `#2F6FEB`-ish
  - Drumlin green `#1F9D6B`-ish
  - Gorse yellow `#F5B83D`-ish
  - Heather purple `#8B5CF6`-ish
  - Sandstone coral `#F2775B`-ish
  - Off-white background `#FAFAF7`, deep ink text `#0F172A`
  
  Refine these freely.
- Type: a characterful but readable display face for headings (e.g. a modern grotesk or a soft serif) and a highly legible sans for body text. Base body size of 17–18px.
- Rounded corners (16–24px on cards), soft shadows, light borders and subtle motion: hover lifts and smooth transitions. Respect `prefers-reduced-motion`.
- **Three.js welcome:** use it for the hero "wow". Ideas, pick the best: a slowly morphing iridescent blob, or a stylised low-poly / extruded 3D Northern Ireland landmass with soft glowing pins appearing on it. Keep it light: lazy-load it and fall back to a static gradient on low-power or reduced-motion devices.
- WCAG AA contrast everywhere, fully keyboard accessible, mobile-first. Many users will be on phones.

### Content types: consistent colour + icon system
Every item belongs to one of these types. Each type has one colour and one icon, used identically on chips, cards, map pins, filters and the email:

| type | label | suggested colour |
|---|---|---|
| `consultation` | Have your say | lough blue |
| `planning` | Planning | drumlin green |
| `roadworks` | Roadworks | gorse yellow/amber |
| `policing` | Policing & safety | deep indigo |
| `council_meeting` | Council meetings | heather purple |
| `event` | Events | sandstone coral |
| `funding` | Funding | teal |

## Pages

1. **Home** (`/`)
   - Hero with the 3D/blob moment, the tagline and one big **postcode search** ("Enter your postcode, e.g. BT42 1AA").
   - Live stats strip, e.g. "312 open consultations · 1,204 planning applications this month · 11 councils covered · updated 2 hours ago".
   - "What we track" grid of the 7 types.
   - "How it works": we gather → we sort → you get one simple weekly email.
   - A preview of a weekly digest email.
   - Map teaser.
   - Pricing: free weekly digest for individuals, paid plan for organisations.
   - Testimonials placeholder and footer.
2. **Your Area** (`/area/:postcode`). This is the main personalised dashboard.
   - Header: your council, your District Electoral Area (DEA), your ward and constituency.
   - **"Your representatives"** row: MLAs, councillors for your DEA and your MP, as avatar cards with party colour.
   - Sections for each type, each showing the top 3–5 items with "see all".
   - Mini map with nearby pins.
   - Radius control for planning: 1 / 5 / 10 / 20 km.
   - A "Get this every Sunday" subscribe card.
3. **Consultation Finder** (`/consultations`)
   - Search bar plus filters: topic, department/body, status (open / closing soon / closed), and "affects my area".
   - Cards show the plain-English summary, the body, a "closes in X days" countdown pill and the topics.
   - Sort by closing soonest or newest.
   - Dense list or roomy card view toggle, for organisations versus citizens.
4. **Consultation detail** (`/consultations/:id`)
   - Plain-English summary ("What's this about?", "Who does it affect?", "How do I respond?").
   - Key dates as a timeline, the original source link, a big "Respond on the official site" button, and related consultations.
5. **Funding Finder** (`/funding`)
   - Filters: who can apply (individual / community group / charity / business / farm), amount range, deadline and area.
   - Cards show the amount, the deadline countdown and the funder.
6. **Explore Map** (`/map`). This should look stunning.
   - Full-screen map of all of Northern Ireland using MapLibre GL with a custom muted, minimal basemap (soft greys and gentle water blue), and clustered pins in the type colours.
   - A floating glass-style panel with type toggles, a date-range filter ("this week / this month") and a search box.
   - Optional boundary overlays (council / DEA) with hover highlight.
   - Clicking a pin opens a side sheet with the item. On mobile this becomes a bottom sheet.
   - People can browse anywhere in NI, not just their own area. Optional subtle 3D tilt or terrain.
7. **Council page** (`/councils/:slug`)
   - Council overview, upcoming and recent meetings (agenda/minutes links), councillors grouped by DEA, and that council's planning, roadworks and events.
   - An index page (`/councils`) lists all 11 councils, optionally as a clickable map or grid.
8. **Understand** (`/understand`). Plain-English education on how NI is governed.
   - An interactive "Who does what?" chooser (bins → council; roads → DfI; schools → Department of Education; and so on).
   - A visual layer diagram: Westminster → NI Assembly & Executive → 9 departments → 11 councils → DEAs → wards.
   - A glossary, and short explainer articles such as "What is a consultation and why should I respond?".
9. **Subscribe flow** (`/subscribe`). A friendly multi-step wizard: postcode → confirm area (show council/DEA on a small map) → choose interests (the type chips plus topics like farming, schools, health, transport) → how often (weekly / monthly) → email → plan (free / organisation) → done.
10. **Preferences** (`/preferences?token=...`). Change area, interests and frequency, or unsubscribe. No password: access is by a magic link.
11. **Submit an event** (`/events/submit`). A simple form for community groups to add a coffee morning, church event and so on: title, date/time, place (search or drop a pin), description and contact. Submissions are reviewed before they appear.
12. **Report a problem** (`/report`) plus a public **Corrections** log page.
13. **About** (`/about`). The mission, and the sources we use (a list of every source with its last-updated time).
14. **Editor dashboard** (`/admin`). Internal and simple:
    - A review queue of new items (approve / edit / hide), pending community events, problem reports, the health of each source (last run, item count, errors) and a "Send this week's digest" preview per council.
15. **Weekly email digest template**, built as a table-based HTML email with inline styles that works in Gmail and Outlook.
    - Branded header with a blob motif.
    - Greeting ("Here's your weekly Cervitas summary for Ballymena").
    - Sections in this order:
      1. Have your say (consultations)
      2. You might be interested in
      3. Planning near you
      4. Roadworks
      5. Policing & safety
      6. Upcoming events (council-run / community)
      7. Council meetings (upcoming / concluded, with agenda, minutes and audio links)
    - Each section has at most 3 items plus a "see all" link.
    - A "View on the map" button, "Spotted a mistake? Tell us", a corrections section and a footer with manage-preferences and unsubscribe links.

## Data and API (build against mock data in exactly these shapes)
The backend is a JSON API under `/api`. Please build the frontend as **React + TypeScript + Vite** with a small `api.ts` client, using mock JSON that matches these shapes so it can be wired straight to the real backend.

```ts
type ItemType = 'consultation'|'planning'|'roadworks'|'policing'|'council_meeting'|'event'|'funding';

interface Item {
  id: string;
  type: ItemType;
  title: string;
  summary: string;               // short plain-English summary
  body?: string;                 // longer text/HTML (detail view only)
  url: string;                   // original source page
  source: { id: string; name: string };    // e.g. "Department for Infrastructure"
  published_at: string | null;   // ISO datetimes
  starts_at: string | null;      // events, roadworks, meetings
  ends_at: string | null;
  closes_at: string | null;      // consultations & funding deadlines
  status: 'open'|'closed'|'upcoming'|'current'|'past'|null;
  location: { lat: number; lng: number; label: string } | null;
  council: { slug: string; name: string } | null;
  topics: string[];              // e.g. ["transport","farming"]
  extra: Record<string, any>;    // type-specific: planning {reference, proposal, applicant}, funding {amount_min, amount_max, eligibility[]}, meeting {committee, agenda_url, minutes_url, audio_url}, roadworks {road, severity, diversion}
}

GET  /api/stats            -> { counts: Record<ItemType, number>, sources: number, councils: 11, updated_at: string }
GET  /api/area?postcode=   -> { postcode, lat, lng, council:{slug,name}, dea:{name}|null, ward:string, constituency:string,
                                representatives: {name, role:'MLA'|'Councillor'|'MP', party, photo_url|null, url|null}[] }
GET  /api/items?type=&council=&near=lat,lng&radius_km=&q=&topic=&status=&sort=&limit=&offset= -> { items: Item[], total: number }
GET  /api/items/:id        -> Item & { related: Item[] }
GET  /api/map?types=&bbox=&from=&to=     -> GeoJSON FeatureCollection (properties = Item minus body)
GET  /api/boundaries/councils  -> GeoJSON   |   GET /api/boundaries/deas -> GeoJSON
GET  /api/councils         -> {slug,name,item_counts}[]  |  GET /api/councils/:slug -> council + meetings + councillors
GET  /api/topics           -> {slug,label,count}[]
GET  /api/sources          -> {id,name,url,type,last_run_at,last_ok,item_count}[]
POST /api/subscribe        {email, postcode, types[], topics[], frequency:'weekly'|'monthly', radius_km, plan:'free'|'org'}
POST /api/events           {title, starts_at, ends_at, location{lat,lng,label}, description, contact_email, organiser}
POST /api/reports          {item_id?, message, email?}
GET  /api/digest/preview?postcode= -> text/html (the rendered email)
```

Example items for mock data (real ones from this week):
- consultation: "E-Scooter Policy – Call for Evidence", Department for Infrastructure, closes 2 March 2027
- roadworks: "Leighinmohr Avenue, Ballymena – Road closure", 4–8 Jan 2027, foul sewer connection, diversion via Grange Road
- planning: "Infill site between 46 Old Park Road, Ballymena and dwelling 65m SW", Mid and East Antrim
- event: "West Church Ballymena Community Fun Day"
- policing: "Appeal follows Ballymena burglary"
- council_meeting: "Full Council Meeting – Braid Arts Centre, Ballymena, 6.30pm"

Deliver polished, responsive, production-quality components. The design should look impressive at first glance while staying simple to use, even for someone using a website for the first time.
