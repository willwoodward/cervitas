import { useEffect, useRef, useState } from 'react'
import { getBoundaries } from '../lib/api'
import { addIcons, newMap, toFC } from '../lib/map'
import type { Item } from '../lib/types'

/** Small static-feeling map: your DEA outlined, nearby notices as icons. */
export function MiniMap({ center, dea, items }: { center: [number, number]; dea?: string | null; items: Item[] }) {
  const el = useRef<HTMLDivElement>(null)
  const mapRef = useRef<ReturnType<typeof newMap> | null>(null)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    if (!el.current) return
    const map = newMap(el.current, { center, zoom: 12.5, bounds: undefined, interactive: false, attributionControl: { compact: true } })
    mapRef.current = map
    map.on('load', async () => {
      addIcons(map)
      map.addSource('items', { type: 'geojson', data: toFC([]) })
      const deas = await getBoundaries('deas')
      const mine = deas.features.filter((f) => f.properties?.name === dea)
      map.addSource('dea', { type: 'geojson', data: { type: 'FeatureCollection', features: mine } })
      map.addLayer({ id: 'dea-fill', type: 'fill', source: 'dea', paint: { 'fill-color': '#2257D6', 'fill-opacity': 0.08 } })
      map.addLayer({ id: 'dea-line', type: 'line', source: 'dea', paint: { 'line-color': '#2257D6', 'line-width': 3 } })
      map.addLayer({ id: 'items', type: 'symbol', source: 'items', layout: { 'icon-image': ['concat', 't-', ['get', 'type']], 'icon-size': 0.9, 'icon-allow-overlap': false } })
      if (mine[0]) {
        const b = new (await import('maplibre-gl')).LngLatBounds()
        const walk = (c: any): void => { if (typeof c[0] === 'number') b.extend(c as [number, number]); else c.forEach(walk) }
        walk((mine[0].geometry as any).coordinates)
        map.fitBounds(b, { padding: 40, duration: 0, maxZoom: 14 })
      }
      setReady(true)
    })
    return () => { setReady(false); map.remove() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center[0], center[1], dea])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    ;(map.getSource('items') as any)?.setData(toFC(items))
  }, [items, ready])

  return <div ref={el} style={{ position: 'absolute', inset: 0 }} aria-label="Map of your local area" role="img" />
}
