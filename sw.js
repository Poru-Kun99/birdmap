// BirdMap offline support.
// - App files: network first, cached copy when there is no coverage.
// - Libraries (cdnjs): served from cache, refreshed in the background.
// - Map tiles: every tile already seen is kept (up to MAX_TILES) so known areas work offline.
// - eBird / weather answers: network first, last answer when offline.
const SHELL = 'birdmap-shell-v5', TILES = 'birdmap-tiles', API = 'birdmap-api', MAX_TILES = 4000;
const LIBS = [
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css',
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js',
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet.markercluster/1.5.3/MarkerCluster.css',
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet.markercluster/1.5.3/leaflet.markercluster.js'
];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL)
    .then(c => c.addAll(['./', ...LIBS]).catch(() => {}))
    .then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k.startsWith('birdmap-shell') && k !== SHELL).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

const isTile = u => /(^|\.)tile\.openstreetmap\.org$|tile\.opentopomap\.org$|arcgisonline\.com$/.test(u.hostname);

async function networkFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const r = await fetch(req);
    if (r.ok) cache.put(req, r.clone());
    return r;
  } catch (err) {
    const hit = await cache.match(req, { ignoreVary: true });
    if (hit) return hit;
    throw err;
  }
}
async function cacheFirst(req, cacheName) {
  const cache = await caches.open(cacheName), hit = await cache.match(req);
  const net = fetch(req).then(r => { if (r.ok) cache.put(req, r.clone()); return r; });
  if (hit) { net.catch(() => {}); return hit; }
  return net;
}
let trimming = false;
async function trimTiles(cache) {
  if (trimming) return;
  trimming = true;
  try {
    const keys = await cache.keys();
    for (let i = 0; i < keys.length - MAX_TILES; i++) await cache.delete(keys[i]);
  } finally { trimming = false; }
}
async function tile(req) {
  const cache = await caches.open(TILES), hit = await cache.match(req);
  if (hit) return hit;
  const r = await fetch(req);
  if (r.ok) { cache.put(req, r.clone()).then(() => trimTiles(cache)); }
  return r;
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const u = new URL(req.url);
  if (isTile(u)) return e.respondWith(tile(req));
  if (u.pathname.includes('/historic/')) return;   // kept by the page in a much smaller form
  if (u.hostname === 'api.ebird.org' || u.hostname === 'api.open-meteo.com') return e.respondWith(networkFirst(req, API));
  if (/catalonia-map-\d+\.bin$/.test(u.pathname)) return;   // the offline map: the page stores it itself
  if (u.hostname === 'cdnjs.cloudflare.com' || u.hostname === 'cdn.jsdelivr.net') return e.respondWith(cacheFirst(req, SHELL));
  if (u.origin === location.origin) return e.respondWith(networkFirst(req, SHELL));
});
