import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import contourSvg from '../assets/contours.svg?raw'
import { getBoundaries } from '../lib/api'
import { TYPE_META } from '../lib/format'
import type { Item } from '../lib/types'

const CENTER = { lng: -6.7, lat: 54.62 }
const K = Math.cos((CENTER.lat * Math.PI) / 180)
const S = 60 // world units per degree of latitude
const proj = (lng: number, lat: number): [number, number] => [(lng - CENTER.lng) * K * S, -(lat - CENTER.lat) * S]
const LAND_H = 1.6

/** The home page's contour lines, as [group, bold, points[]] in world coordinates. */
let contourCache: { g: number; bold: boolean; pts: [number, number][] }[] | null = null
function contours() {
  if (contourCache) return contourCache
  const out: { g: number; bold: boolean; pts: [number, number][] }[] = []
  const groups = contourSvg.matchAll(/<g class="g(\d+)"[^>]*stroke-width="([\d.]+)"[^>]*>([\s\S]*?)<\/g>/g)
  for (const [, g, w, body] of groups) {
    for (const [, d] of body.matchAll(/ d="([^"]+)"/g)) {
      for (const sub of d.split('M').filter(Boolean)) {
        const nums = sub.replace(/[LZz]/g, ' ').trim().split(/[\s,]+/).map(Number)
        const pts: [number, number][] = []
        for (let i = 0; i + 1 < nums.length; i += 2) {
          const lng = (nums[i] - 430) / 370.3 - 8.18, lat = 55.31 - (nums[i + 1] - 85) / 640
          pts.push(proj(lng, lat))
        }
        if (/[Zz]/.test(sub) && pts.length) pts.push(pts[0])
        if (pts.length > 1) out.push({ g: +g, bold: +w > 1.5, pts })
      }
    }
  }
  return (contourCache = out)
}

export interface Map3DHandle { zoom: (f: number) => void; home: () => void }

/** A 3D model of Northern Ireland: council shapes as a solid slab, notices as towers. */
/** inset: how much of the canvas the page's own panel covers (left on wide screens, bottom on phones). */
export default function Map3D({ items, sel, onPick, councils, handle, inset = { left: 0, bottom: 0 } }: {
  items: Item[]; sel: string | null; onPick: (id: string) => void; councils: boolean; handle?: React.MutableRefObject<Map3DHandle | null>
  inset?: { left: number; bottom: number }
}) {
  const ref = useRef<HTMLCanvasElement>(null)
  const api = useRef<{ setItems: (i: Item[], sel: string | null) => void; setCouncils: (on: boolean) => void } | null>(null)
  const pickRef = useRef(onPick)
  pickRef.current = onPick
  const insetRef = useRef(inset)
  insetRef.current = inset
  const resize = useRef<(() => void) | null>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    let renderer: THREE.WebGLRenderer
    try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }) } catch { return }
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1))
    const scene = new THREE.Scene()
    const cam = new THREE.PerspectiveCamera(32, 1, 1, 2000)
    scene.add(new THREE.HemisphereLight(0xffffff, 0xc9d8ee, 2.2))
    const sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(-50, 90, -40); scene.add(sun)
    const junk: { dispose: () => void }[] = []
    const keep = <T extends { dispose: () => void }>(o: T) => { junk.push(o); return o }

    // land
    const land = new THREE.Group(); scene.add(land)
    const landMat = keep(new THREE.MeshLambertMaterial({ color: '#FFFFFF' }))
    const sideMat = keep(new THREE.MeshLambertMaterial({ color: '#2F5FCB' }))
    const lineMat = keep(new THREE.LineBasicMaterial({ color: '#0F172A', transparent: true, opacity: 0.55 }))
    const coastMat = keep(new THREE.LineBasicMaterial({ color: '#1B3F8F' }))
    const borders = new THREE.Group(); land.add(borders)

    // contour lines that draw themselves on, like the home page
    const thinMat = keep(new THREE.LineBasicMaterial({ color: '#2257D6', transparent: true, opacity: 0.4 }))
    const boldMat = keep(new THREE.LineBasicMaterial({ color: '#2257D6', transparent: true, opacity: 0.8 }))
    const drawing: { geo: THREE.BufferGeometry; n: number; delay: number }[] = []
    for (const c of contours()) {
      const geo = keep(new THREE.BufferGeometry().setFromPoints(c.pts.map(([x, z]) => new THREE.Vector3(x, LAND_H + 0.04, z))))
      geo.setDrawRange(0, still ? Infinity : 0)
      land.add(new THREE.Line(geo, c.bold ? boldMat : thinMat))
      drawing.push({ geo, n: c.pts.length, delay: 0.3 + c.g * 0.075 })
    }
    let born = 0
    getBoundaries('councils').then((fc) => {
      for (const f of fc.features) {
        const g = f.geometry
        const polys = g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : []
        for (const poly of polys) {
          const pts = (r: number[][]) => r.map(([x, y]) => { const [a, b] = proj(x, y); return new THREE.Vector2(a, -b) })
          const shape = new THREE.Shape(pts(poly[0]))
          for (const hole of poly.slice(1)) shape.holes.push(new THREE.Path(pts(hole)))
          const geo = keep(new THREE.ExtrudeGeometry(shape, { depth: LAND_H, bevelEnabled: false }))
          geo.rotateX(-Math.PI / 2)
          land.add(new THREE.Mesh(geo, [landMat, sideMat]))
          const line = keep(new THREE.BufferGeometry().setFromPoints(poly[0].map(([x, y]) => { const [a, b] = proj(x, y); return new THREE.Vector3(a, LAND_H + 0.02, b) })))
          borders.add(new THREE.Line(line, lineMat))
          const coast = keep(new THREE.BufferGeometry().setFromPoints(poly[0].map(([x, y]) => { const [a, b] = proj(x, y); return new THREE.Vector3(a, LAND_H + 0.03, b) })))
          land.add(new THREE.Line(coast, coastMat))
        }
      }
      borders.visible = councilsOn
      ask()
    }).catch(() => {})

    // towers
    const cyl = keep(new THREE.CylinderGeometry(1, 1, 1, 28)); cyl.translate(0, 0.5, 0)
    const blue = keep(new THREE.MeshLambertMaterial({ color: '#2257D6', emissive: '#1B3F8F', emissiveIntensity: 0.35 }))
    const dark = keep(new THREE.MeshLambertMaterial({ color: '#0F172A' }))
    const texCache = new Map<string, THREE.Texture>()
    const tex = (key: string, draw: (g: CanvasRenderingContext2D) => void) => {
      let t = texCache.get(key)
      if (t) return t
      const c = document.createElement('canvas'); c.width = c.height = 128
      draw(c.getContext('2d')!)
      t = keep(new THREE.CanvasTexture(c)); t.colorSpace = THREE.SRGBColorSpace
      texCache.set(key, t)
      return t
    }
    const num = (n: number, on: boolean) => tex(`n${n}${on}`, (g) => {
      g.beginPath(); g.arc(64, 64, 60, 0, 7); g.fillStyle = on ? '#0F172A' : '#2257D6'; g.fill()
      g.beginPath(); g.arc(64, 64, 49, 0, 7); g.fillStyle = '#fff'; g.fill()
      g.fillStyle = '#0F172A'; g.font = `700 ${n > 99 ? 42 : 54}px 'Bricolage Grotesque', Verdana, sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(String(n), 64, 68)
    })
    const icon = (kind: Item['type'], on: boolean) => tex(`${kind}${on}`, (g) => {
      const t = TYPE_META[kind]
      const rr = (x: number, y: number, w: number, r: number) => { g.beginPath(); g.roundRect(x, y, w, w, r) }
      rr(4, 4, 120, 42); g.fillStyle = on ? '#0F172A' : '#fff'; g.fill()
      rr(14, 14, 100, 33); g.fillStyle = t.bg; g.fill()
      g.translate(35, 35); g.scale(2.42, 2.42); g.strokeStyle = t.fg; g.lineWidth = 2; g.lineCap = g.lineJoin = 'round'; g.stroke(new Path2D(t.path))
    })
    type Tower = { mesh: THREE.Mesh; tag: THREE.Sprite; it: Item[]; h: number; to: number; x: number; z: number; hot: boolean }
    let towers: Tower[] = []
    let items: Item[] = [], selId: string | null = null, councilsOn = councils

    // camera
    const HOME = { yaw: -0.17, pitch: 0.92, dist: 150, x: 0, z: 0 }
    const goal = { ...HOME }, now = { ...HOME, pitch: 1.5 }
    let W = 1, H = 1, level = -99, raf = 0, dead = false, last = 0
    const upp = (d: number) => (2 * d * Math.tan((16 * Math.PI) / 180)) / H

    function cluster() {
      const L = Math.round(Math.log(HOME.dist / goal.dist) / Math.log(1.6))
      if (L === level && towers.length) return
      level = L
      const r = 46 * upp(HOME.dist / Math.pow(1.6, L))
      const G: { x: number; z: number; it: Item[] }[] = []
      for (const i of items) {
        if (!i.location) continue
        const [x, z] = proj(i.location.lng, i.location.lat)
        const g = i.id === selId ? null : G.find((g) => Math.hypot(g.x - x, g.z - z) < r)
        if (g) g.it.push(i); else G.push({ x, z, it: [i] })
      }
      for (const t of towers) { scene.remove(t.mesh); scene.remove(t.tag); t.tag.material.dispose() }
      towers = G.map((g) => {
        const mesh = new THREE.Mesh(cyl, blue); mesh.position.set(g.x, LAND_H, g.z); scene.add(mesh)
        const tag = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthTest: false, depthWrite: false })); tag.renderOrder = 10; scene.add(tag)
        return { mesh, tag, it: g.it, h: 0, to: 0, x: g.x, z: g.z, hot: false }
      })
      paintTowers()
    }
    function paintTowers() {
      for (const t of towers) {
        const n = t.it.length
        t.hot = t.it.some((i) => i.id === selId)
        t.to = 1.6 + Math.log2(n) * 2.6
        t.tag.material.map = n === 1 ? icon(t.it[0].type, t.hot) : num(n, t.hot)
        t.tag.material.needsUpdate = true
        t.mesh.material = t.hot ? dark : blue
        t.tag.renderOrder = t.hot ? 20 : 10
      }
    }
    function clamp() {
      goal.dist = Math.max(HOME.dist / 8, Math.min(HOME.dist * 1.3, goal.dist))
      goal.pitch = Math.max(0.35, Math.min(1.45, goal.pitch))
      goal.x = Math.max(-90, Math.min(90, goal.x)); goal.z = Math.max(-70, Math.min(70, goal.z))
    }
    const zoom = (f: number) => { goal.dist /= f; clamp(); cluster(); ask() }
    const home = () => { Object.assign(goal, HOME); cluster(); ask() }
    if (handle) handle.current = { zoom, home }

    function frame(ts: number) {
      raf = 0
      if (dead) return
      const dt = Math.min(0.05, (ts - last) / 1000 || 0.016); last = ts
      let busy = false
      const f = still ? 1 : 1 - Math.exp(-dt * 6)
      for (const k of Object.keys(goal) as (keyof typeof goal)[]) {
        const d = goal[k] - now[k]
        if (Math.abs(d) > 0.0008) { now[k] += d * f; busy = true } else now[k] = goal[k]
      }
      if (!born) born = ts
      const age = (ts - born) / 1000
      if (!still && age < 4.2) {
        for (const d of drawing) {
          const t = Math.max(0, Math.min(1, (age - d.delay) / 1.8))
          const e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2
          d.geo.setDrawRange(0, Math.ceil(d.n * e))
        }
        busy = true
      }
      const sc = Math.min(1, now.dist / HOME.dist), u = upp(now.dist)
      for (const t of towers) {
        const d = t.to - t.h
        if (Math.abs(d) > 0.01) { t.h += still ? d : d * (1 - Math.exp(-dt * 5)); busy = true } else t.h = t.to
        const one = t.it.length === 1, r = (one ? 0.18 : 0.95) * sc, top = t.h * sc
        t.mesh.scale.set(r, Math.max(0.001, top), r)
        const px = (one ? 40 : 38) * (t.hot ? 1.18 : 1)
        t.tag.scale.set(px * u, px * u, 1)
        t.tag.position.set(t.x, LAND_H + top + 15 * u, t.z)
      }
      cam.position.set(now.x + Math.sin(now.yaw) * Math.cos(now.pitch) * now.dist, Math.sin(now.pitch) * now.dist, now.z + Math.cos(now.yaw) * Math.cos(now.pitch) * now.dist)
      cam.lookAt(now.x, 0, now.z)
      renderer.render(scene, cam)
      if (busy) ask()
    }
    const ask = () => { if (!raf && !dead) raf = requestAnimationFrame(frame) }
    function size() {
      const w = canvas!.clientWidth, h = canvas!.clientHeight
      if (!w || !h) return
      W = w; H = h
      renderer.setSize(w, h, false)
      cam.aspect = w / h
      // Centre NI in the part of the canvas the panel leaves visible, and size it to fit there.
      const left = Math.min(insetRef.current.left, w * 0.6), bottom = Math.min(insetRef.current.bottom, h * 0.6)
      cam.setViewOffset(w, h, -left / 2, bottom / 2, w, h); cam.updateProjectionMatrix()
      const vw = Math.max(w - left - 32, 80), vh = Math.max(h - bottom - 24, 80)
      const fresh = goal.dist === HOME.dist
      HOME.dist = (Math.max((120 * vh) / vw, 90) * (h / vh)) / (2 * Math.tan((16 * Math.PI) / 180))
      if (!towers.length || fresh) { goal.dist = now.dist = HOME.dist }
      level = -99; cluster(); ask()
    }

    // input
    const P = new THREE.Vector3()
    function hit(e: PointerEvent) {
      const b = canvas!.getBoundingClientRect(), mx = e.clientX - b.left, my = e.clientY - b.top
      let best: Tower | null = null, bd = 30
      for (const t of towers) {
        P.copy(t.tag.position).project(cam)
        const d = Math.hypot((P.x + 1) / 2 * W - mx, (1 - P.y) / 2 * H - my)
        if (d < bd) { bd = d; best = t }
      }
      return best
    }
    const pts = new Map<number, [number, number]>()
    let moved = 0, pinch = 0
    let rotating = false
    const pd = (e: PointerEvent) => { pts.set(e.pointerId, [e.clientX, e.clientY]); moved = 0; pinch = 0; rotating = e.button === 2 || e.shiftKey || e.ctrlKey; canvas.setPointerCapture?.(e.pointerId) }
    const pm = (e: PointerEvent) => {
      const a = pts.get(e.pointerId)
      if (!a) { canvas.style.cursor = hit(e) ? 'pointer' : 'grab'; return }
      const dx = e.clientX - a[0], dy = e.clientY - a[1]
      pts.set(e.pointerId, [e.clientX, e.clientY]); moved += Math.abs(dx) + Math.abs(dy)
      if (pts.size > 1) {
        const [p, q] = [...pts.values()], d = Math.hypot(p[0] - q[0], p[1] - q[1])
        if (pinch) zoom(d / pinch)
        pinch = d; return
      }
      if (moved <= 5) return
      canvas.style.cursor = 'grabbing'
      if (rotating) { goal.yaw -= dx * 0.006; goal.pitch += dy * 0.005; clamp(); now.yaw = goal.yaw; now.pitch = goal.pitch }
      else {
        // Pan: move the ground with the pointer, in the camera's own left/right and forward/back.
        const k = upp(now.dist), sy = Math.sin(now.yaw), cy = Math.cos(now.yaw), fy = 1 / Math.max(0.45, Math.sin(now.pitch))
        goal.x -= (dx * cy + dy * sy * fy) * k
        goal.z -= (-dx * sy + dy * cy * fy) * k
        clamp(); now.x = goal.x; now.z = goal.z
      }
      ask()
    }
    const pu = (e: PointerEvent) => {
      if (!pts.has(e.pointerId)) return
      pts.delete(e.pointerId); pinch = 0
      if (moved > 5 || e.type !== 'pointerup') return
      const t = hit(e)
      if (!t) return
      if (t.it.length === 1 || goal.dist <= HOME.dist / 6) pickRef.current(t.it[0].id)
      else { goal.x = t.x; goal.z = t.z; zoom(2.2) }
    }
    // Zoom in proportion to how far the wheel or trackpad moved: a trackpad sends many small steps and a
    // mouse a few big ones, so a fixed step per event felt jumpy on one and sluggish on the other.
    const wh = (e: WheelEvent) => {
      e.preventDefault()
      const px = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? window.innerHeight : 1)
      zoom(Math.exp(Math.max(-0.4, Math.min(0.4, -px * (e.ctrlKey ? 0.01 : 0.0025)))))
    }
    const kd = (e: KeyboardEvent) => {
      const dir: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
      const a = dir[e.key]
      if (a && e.shiftKey) { goal.yaw += a[0] * 0.2; goal.pitch -= a[1] * 0.12 }
      else if (a) {
        const k = upp(goal.dist) * 60, sy = Math.sin(goal.yaw), cy = Math.cos(goal.yaw)
        goal.x += (a[0] * cy + a[1] * sy) * k; goal.z += (-a[0] * sy + a[1] * cy) * k
      }
      else if (e.key === '+' || e.key === '=') zoom(1.3)
      else if (e.key === '-') zoom(1 / 1.3)
      else return
      e.preventDefault(); clamp(); ask()
    }
    const ctx = (e: Event) => e.preventDefault()
    const ev = { contextmenu: ctx, pointerdown: pd, pointermove: pm, pointerup: pu, pointercancel: pu, wheel: wh, keydown: kd } as const
    for (const [n, fn] of Object.entries(ev)) canvas.addEventListener(n, fn as EventListener, { passive: false })
    const ro = new ResizeObserver(size); ro.observe(canvas)
    resize.current = size

    api.current = {
      setItems: (i, s) => {
        items = i
        if (s && s !== selId) {
          const it = i.find((x) => x.id === s)
          if (it?.location) { const [x, z] = proj(it.location.lng, it.location.lat); goal.x = x; goal.z = z; goal.dist = Math.min(goal.dist, HOME.dist / 2.4); clamp() }
        }
        selId = s; level = -99; cluster(); ask()
      },
      setCouncils: (on) => { councilsOn = on; borders.visible = on; ask() },
    }
    return () => {
      dead = true; cancelAnimationFrame(raf); ro.disconnect()
      for (const [n, fn] of Object.entries(ev)) canvas.removeEventListener(n, fn as EventListener)
      for (const t of towers) t.tag.material.dispose()
      junk.forEach((o) => o.dispose()); renderer.dispose()
      api.current = null
      if (handle) handle.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => { api.current?.setItems(items, sel) }, [items, sel])
  useEffect(() => { api.current?.setCouncils(councils) }, [councils])

  useEffect(() => { resize.current?.() }, [inset.left, inset.bottom])

  return (
    <canvas ref={ref} tabIndex={0} role="img" aria-label="3D map of Northern Ireland. Drag to move it, right-drag or Shift-drag to turn it, or use the arrow keys (Shift to turn). The same notices are in the list."
      style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', background: '#DCE8EE', cursor: 'grab', touchAction: 'none', zIndex: 1 }} />
  )
}
