// Cervitas service worker: makes the site open fast and work offline with what you last saw.
// - Pages: network first, falling back to the last copy of the app (it's a single-page app).
// - Built files (/assets/, hashed names): cache first; they never change.
// - Data (data/*.json): the app asks for ?v=<build id>, which changes every deploy. A versioned URL is served from
//   the cache, and when a new version is stored the older ones are deleted, so a deploy always means fresh data.
//   Unversioned data is network first. Nothing is cached forever: each deploy replaces it.
// - Other sites (map tiles, fonts, the API in live mode): left to the browser.
const SHELL = 'cervitas-shell-v1'
const ASSETS = 'cervitas-assets-v1'
const DATA = 'cervitas-data-v1'
const KEEP = [SHELL, ASSETS, DATA]
const scope = new URL(self.registration.scope)
const INDEX = new URL('./', scope).href

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.add(new Request(INDEX, { cache: 'reload' }))).catch(() => {}).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => !KEEP.includes(k)).map((k) => caches.delete(k)))).then(() => self.clients.claim()))
})

async function networkFirst(req, cacheName, fallbackUrl) {
  const cache = await caches.open(cacheName)
  try {
    const res = await fetch(req)
    if (res.ok) cache.put(fallbackUrl || req, res.clone())
    return res
  } catch (err) {
    const hit = await cache.match(fallbackUrl || req)
    if (hit) return hit
    throw err
  }
}

async function cacheFirst(req, cacheName) {
  const cache = await caches.open(cacheName)
  const hit = await cache.match(req)
  if (hit) return hit
  const res = await fetch(req)
  if (res.ok) cache.put(req, res.clone())
  return res
}

async function versionedData(req, url) {
  const cache = await caches.open(DATA)
  const hit = await cache.match(req)
  if (hit) return hit
  try {
    const res = await fetch(req)
    if (res.ok) {
      await cache.put(req, res.clone())
      // Drop this file's copies from older builds.
      const v = url.searchParams.get('v')
      for (const old of await cache.keys()) {
        const o = new URL(old.url)
        if (o.pathname === url.pathname && o.searchParams.get('v') !== v) cache.delete(old)
      }
    }
    return res
  } catch (err) {
    // Offline: the newest copy we have of this file, from any build.
    for (const old of (await cache.keys()).reverse()) if (new URL(old.url).pathname === url.pathname) return cache.match(old)
    throw err
  }
}

self.addEventListener('fetch', (e) => {
  const req = e.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== scope.origin || !url.pathname.startsWith(scope.pathname)) return
  const path = url.pathname.slice(scope.pathname.length)
  if (req.mode === 'navigate') return e.respondWith(networkFirst(req, SHELL, INDEX))
  if (path.startsWith('assets/')) return e.respondWith(cacheFirst(req, ASSETS))
  if (path.startsWith('data/') && path.endsWith('.json')) {
    return e.respondWith(url.searchParams.has('v') ? versionedData(req, url) : networkFirst(req, DATA))
  }
  if (path.startsWith('icons/') || path === 'favicon.svg' || path === 'manifest.webmanifest') return e.respondWith(networkFirst(req, SHELL))
})
