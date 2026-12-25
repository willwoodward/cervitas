/** Notice markers that cluster and split smoothly.
 *
 *  The clusters are worked out here (with supercluster), not by the map, so every ring and icon knows
 *  exactly which bubble it came from. That lets them move as one:
 *  - zooming in, the rings and icons inside a bubble slide out of it;
 *  - zooming out, they slide into the bubble that takes them in, which fades in as they arrive;
 *  - a bubble whose contents haven't changed stays where it is, with no animation.
 *  Rings and icons are both HTML markers, so they're drawn at the same moment. */
import Supercluster from 'supercluster'
import { CLUSTER_TYPES, donut, iconImage, maplibregl } from './map'
import { TYPE_META } from './format'
import type { Item, ItemType } from './types'

type Leaf = { id: string; type: ItemType; title: string }
type Counts = Record<string, number>
type Node = {
  key: string // stable while the same notices are inside: an id for a single notice, `c:<count>:<a leaf id>` for a cluster
  at: [number, number]
  count: number
  leaves: string[] // ids of the notices inside (just the one for a single notice)
  clusterId?: number
  props: Record<string, number | string>
}
type Shown = { node: Node; marker: maplibregl.Marker; wrap: HTMLElement; anim?: number }

const BASE_MS = 420
// Local browser tests can slow the animation down (window.__clMs) to take pictures of it mid-way.
const animMs = () => (import.meta.env.DEV && (window as unknown as { __clMs?: number }).__clMs) || BASE_MS
const ease = (t: number) => 1 - (1 - t) ** 3

const iconUrls = new Map<string, string>()
function iconUrl(kind: ItemType) {
  let url = iconUrls.get(kind)
  if (!url) {
    const img = iconImage(kind), c = document.createElement('canvas')
    c.width = img.width; c.height = img.height
    c.getContext('2d')!.putImageData(img, 0, 0)
    url = c.toDataURL()
    iconUrls.set(kind, url)
  }
  return url
}

export interface Clusters {
  setData(items: Item[]): void
  setSelected(id: string | null): void
  destroy(): void
}

export function createClusters(map: maplibregl.Map, opts: {
  onPick: (id: string) => void
  onHover?: (id: string | null, at: [number, number]) => void
  radius?: number
  maxZoom?: number
}): Clusters {
  const maxZoom = opts.maxZoom ?? 13
  let index: Supercluster<Leaf, Counts> | null = null
  let shown = new Map<string, Shown>()
  let lastZ = -1, lastData = 0, dataVersion = 0, lastLevel: ReturnType<typeof level>
  let selected: string | null = null
  let finishing: (() => void)[] = []

  const build = (items: Item[]) => {
    const sc = new Supercluster<Leaf, Counts>({
      radius: opts.radius ?? 44, maxZoom, extent: 512,
      map: (p) => Object.fromEntries(CLUSTER_TYPES.map((t) => [t, p.type === t ? 1 : 0])),
      reduce: (acc, p) => { for (const t of CLUSTER_TYPES) acc[t] = (acc[t] || 0) + (p[t] || 0) },
    })
    sc.load(items.filter((i) => i.location).map((i) => ({
      type: 'Feature', geometry: { type: 'Point', coordinates: [i.location!.lng, i.location!.lat] },
      properties: { id: i.id, type: i.type, title: i.title },
    })))
    return sc
  }

  // Every node at a zoom level, worked out once (per data) and reused while you pan: moving the map then
  // only means checking which are in view.
  let levels = new Map<number, { nodes: Node[]; owner: Map<string, string>; byKey: Map<string, Node> }>()
  const level = (z: number) => {
    let lv = levels.get(z)
    if (lv || !index) return lv
    const nodes = index.getClusters([-180, -85, 180, 85], z).map((f): Node => {
      const p = f.properties as Record<string, number | string>
      const at = f.geometry.coordinates as [number, number]
      if (p.cluster) {
        const cid = p.cluster_id as number
        const leaves = index!.getLeaves(cid, Infinity).map((l) => l.properties.id)
        let first = leaves[0]
        for (const l of leaves) if (l < first) first = l
        return { key: `c:${leaves.length}:${first}`, at, count: leaves.length, leaves, clusterId: cid, props: p }
      }
      return { key: p.id as string, at, count: 1, leaves: [p.id as string], props: p }
    })
    const owner = new Map<string, string>()
    for (const n of nodes) for (const l of n.leaves) owner.set(l, n.key)
    lv = { nodes, owner, byKey: new Map(nodes.map((n) => [n.key, n])) }
    levels.set(z, lv)
    return lv
  }
  // The view, plus a small margin so markers are ready just before they scroll in.
  const box = (pad: number) => {
    const b = map.getBounds(), x = (b.getEast() - b.getWest()) * pad, y = (b.getNorth() - b.getSouth()) * pad
    return (at: [number, number]) => at[0] >= b.getWest() - x && at[0] <= b.getEast() + x && at[1] >= b.getSouth() - y && at[1] <= b.getNorth() + y
  }

  const element = (n: Node) => {
    const wrap = document.createElement('div')
    wrap.className = 'cl-wrap'
    if (n.clusterId != null) {
      const cid = n.clusterId, at = n.at
      wrap.append(donut(n.props as Record<string, number>, () => {
        const z = Math.min(index!.getClusterExpansionZoom(cid), maxZoom + 1)
        map.easeTo({ center: at, zoom: z + 0.3 })
      }))
    } else {
      const id = n.key, type = n.props.type as ItemType
      const b = document.createElement('button')
      b.type = 'button'
      b.className = 'cl-pin'
      b.setAttribute('aria-label', `${TYPE_META[type].label}: ${n.props.title}`)
      const img = document.createElement('img')
      img.src = iconUrl(type); img.alt = ''; img.width = img.height = 40
      b.append(img)
      b.addEventListener('click', (e) => { e.stopPropagation(); opts.onPick(id) })
      if (opts.onHover) {
        b.addEventListener('mouseenter', () => opts.onHover!(id, n.at))
        b.addEventListener('mouseleave', () => opts.onHover!(null, n.at))
      }
      wrap.append(b)
      if (selected) wrap.classList.add(id === selected ? 'sel' : 'dim')
    }
    return wrap
  }

  // Slide a marker from one place to another (in map coordinates, so it stays right while the map moves).
  const slide = (s: Shown, from: [number, number], to: [number, number], done?: () => void) => {
    if (s.anim) cancelAnimationFrame(s.anim)
    const t0 = performance.now(), MS = animMs()
    const end = () => { s.anim = undefined; s.marker.setLngLat(to); done?.() }
    finishing.push(end)
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / MS), e = ease(k)
      s.marker.setLngLat([from[0] + (to[0] - from[0]) * e, from[1] + (to[1] - from[1]) * e])
      if (k < 1) s.anim = requestAnimationFrame(step)
      else { finishing = finishing.filter((f) => f !== end); end() }
    }
    s.marker.setLngLat(from)
    s.anim = requestAnimationFrame(step)
  }

  const add = (n: Node) => {
    const wrap = element(n)
    const s: Shown = { node: n, wrap, marker: new maplibregl.Marker({ element: wrap }).setLngLat(n.at).addTo(map) }
    shown.set(n.key, s)
    return s
  }

  const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

  const render = () => {
    if (!index) return
    const z = Math.max(0, Math.min(maxZoom + 1, Math.floor(map.getZoom())))
    const zoomed = z !== lastZ && lastZ !== -1 && lastData === dataVersion
    // A new step starts: put anything still moving where it's going.
    if (zoomed) for (const f of finishing.splice(0)) f()
    const lv = level(z)
    if (!lv) return
    const near = box(0.1), visible = box(0)
    const nodes = lv.nodes.filter((n) => near(n.at))
    const nextKeys = new Set(nodes.map((n) => n.key))
    const animate = zoomed && !reduced()
    const prevAt = new Map([...shown].map(([k, s]) => [k, s.node.at]))
    const seen = (a: [number, number], b: [number, number]) => visible(a) || visible(b) // only animate what you can see

    // Gone: slide into the node that now holds them (zooming out), or just go.
    for (const [k, s] of shown) {
      if (nextKeys.has(k)) continue
      shown.delete(k)
      const into = animate && z < lastZ ? lv.owner.get(s.node.leaves[0]) : undefined
      const target = into ? lv.byKey.get(into) : undefined
      if (target && seen(s.node.at, target.at)) {
        s.wrap.classList.add('leaving')
        slide(s, s.node.at, target.at, () => s.marker.remove())
      } else s.marker.remove()
    }
    // Kept: same notices inside, so no animation (a cluster can move a hair between zoom levels).
    // New: slide out of the bubble they were in (zooming in), or fade in where they merge (zooming out).
    for (const n of nodes) {
      const s = shown.get(n.key)
      if (s) {
        if (s.node.at[0] !== n.at[0] || s.node.at[1] !== n.at[1]) s.marker.setLngLat(n.at)
        s.node = n
        continue
      }
      const fresh = add(n)
      if (!animate) continue
      if (z > lastZ) {
        const parent = lastLevel?.owner.get(n.leaves[0])
        const from = parent ? prevAt.get(parent) ?? lastLevel?.byKey.get(parent)?.at : undefined
        if (from && parent !== n.key && seen(from, n.at)) slide(fresh, from, n.at)
      } else if (visible(n.at)) {
        fresh.wrap.classList.add('arriving')
      }
    }
    lastLevel = lv
    lastZ = z
    lastData = dataVersion
  }

  let raf = 0
  const schedule = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; render() }) }
  map.on('move', schedule)
  map.on('moveend', schedule)

  return {
    setData(items) {
      index = build(items)
      dataVersion++
      // Filters changed: redraw at once, without animation.
      for (const f of finishing.splice(0)) f()
      for (const s of shown.values()) s.marker.remove()
      shown = new Map()
      levels = new Map()
      lastLevel = undefined
      render()
    },
    setSelected(id) {
      selected = id
      for (const [k, s] of shown) {
        if (s.node.clusterId != null) continue
        s.wrap.classList.toggle('sel', !!id && k === id)
        s.wrap.classList.toggle('dim', !!id && k !== id)
      }
    },
    destroy() {
      map.off('move', schedule); map.off('moveend', schedule)
      if (raf) cancelAnimationFrame(raf)
      for (const s of shown.values()) { if (s.anim) cancelAnimationFrame(s.anim); s.marker.remove() }
      shown = new Map()
    },
  }
}
