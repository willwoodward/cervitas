import { useEffect, useRef } from 'react'
import { maplibregl, newMap } from '../lib/map'

export default function PinPicker({ value, onChange }: { value: { lat: number; lng: number } | null; onChange: (v: { lat: number; lng: number }) => void }) {
  const el = useRef<HTMLDivElement>(null)
  const marker = useRef<maplibregl.Marker | null>(null)
  useEffect(() => {
    if (!el.current) return
    const map = newMap(el.current)
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right')
    map.on('click', (e) => onChange({ lat: e.lngLat.lat, lng: e.lngLat.lng }))
    ;(el.current as any).__map = map
    return () => map.remove()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {
    const map = (el.current as any)?.__map as maplibregl.Map | undefined
    if (!map || !value) return
    if (!marker.current) marker.current = new maplibregl.Marker({ color: '#C94A2A' }).setLngLat([value.lng, value.lat]).addTo(map)
    else marker.current.setLngLat([value.lng, value.lat])
  }, [value])
  return <div ref={el} style={{ position: 'absolute', inset: 0 }} />
}
