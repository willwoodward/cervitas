import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { getBoundaries } from '../lib/api'
import { addIcons, newMap, toFC } from '../lib/map'
import type { Item } from '../lib/types'

/** Small static-feeling map: your DEA outlined, nearby notices as icons. It doesn't pan or zoom, but each
 *  icon opens its notice. */
export function MiniMap({ center, dea, items }: { center: [number, number]; dea?: string | null; items: Item[] }) {
  const el = useRef<HTMLDivElement>(null)
  const mapRef = useRef<ReturnType<typeof newMap> | null>(null)
  const [ready, setReady] = useState(false)
  const nav = useNavigate()

  useEffect(() => {
    if (!el.current) return
    // No panning or zooming, but mouse events stay on so the icons can be clicked.
    const still = { dragPan: false, scrollZoom: false, boxZoom: false, dragRotate: false, keyboard: false, doubleClickZoom: false, touchZoomRotate: false, touchPitch: false }
    const map = newMap(el.current, { center, zoom: 12.5, bounds: undefined, ...still, attributionControl: { compact: true } })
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
      map.on('click', 'items', (e) => { const id = e.features?.[0]?.properties?.id; if (id) nav(`/item/${id}`) })
      map.on('mouseenter', 'items', (e) => { map.getCanvas().style.cursor = 'pointer'; map.getCanvas().title = e.features?.[0]?.properties?.title || '' })
      map.on('mouseleave', 'items', () => { map.getCanvas().style.cursor = ''; map.getCanvas().title = '' })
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
