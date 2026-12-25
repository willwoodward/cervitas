export type ItemType = 'consultation' | 'planning' | 'roadworks' | 'policing' | 'council_meeting' | 'event' | 'funding'

export interface Ref { slug: string; name: string }

export interface Item {
  id: string
  type: ItemType
  title: string
  summary: string
  body?: string
  url: string
  source: { id: string; name: string }
  published_at: string | null
  starts_at: string | null
  ends_at: string | null
  closes_at: string | null
  status: 'open' | 'closed' | 'upcoming' | 'current' | 'past' | null
  location: { lat: number; lng: number; label: string; approx?: string } | null
  council: Ref | null
  dea: string | null
  topics: string[]
  extra: Record<string, any>
  distance_km?: number | null
  related?: Item[]
}

export interface Person {
  name: string
  role: 'MP' | 'MLA' | 'Councillor'
  party: string | null
  party_colour: string
  initials: string
  photo_url: string | null
  url: string | null
  area: string | null
  /** Councillors: contact details from the council's own list, where it gives them */
  phone?: string | null
  email?: string | null
}

export interface Area {
  postcode: string
  lat: number
  lng: number
  council: Ref | null
  dea: { name: string } | null
  ward: string | null
  constituency: string | null
  assembly_constituency: string | null
  place_name: string | null
  representatives: Person[]
}

export interface Stats {
  counts: Record<ItemType, number>
  open_consultations: number
  planning_last_30_days: number
  sources: number
  councils: number
  updated_at: string | null
}

export interface CouncilSummary {
  slug: string
  name: string
  official_name: string
  website: string
  item_counts: Record<ItemType, number>
}

export interface CouncilDetail extends CouncilSummary {
  deas: string[]
  meetings: { upcoming: Item[]; recent: Item[] }
  councillors: (Person & { council_slug?: string })[]
  planning: Item[]
  roadworks: Item[]
  events: Item[]
  consultations: Item[]
}

export interface Topic { slug: string; label: string; count: number }

/** Source health, for the /status page */
export interface SourceHealth {
  id: string
  name: string
  state: 'ok' | 'warning' | 'failing' | 'new' | 'unreachable'
  usual: number | null
  last_run_at: string | null
  last_ok: boolean | null
  last_count: number | null
  reason: string
}

export interface SourceInfo {
  id: string
  name: string
  url: string
  type: ItemType
  group: string
  last_run_at: string | null
  last_ok: boolean | null
  item_count: number
  error: string | null
}

export interface Correction { id: number; item_id: string | null; public_note: string; resolved_at: string; title: string | null }

export interface ItemQuery {
  type?: string
  council?: string
  near?: [number, number]
  radius_km?: number
  q?: string
  topic?: string
  status?: string
  sort?: 'closing' | 'newest' | 'soonest' | 'distance'
  scope?: string
  limit?: number
  offset?: number
}
