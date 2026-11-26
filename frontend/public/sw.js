/* Service worker de Dahira Manager : rend l'application installable et accélère son ouverture.
   Règle de sécurité : les appels à l'API (données des membres, finances, jeton de connexion) ne sont
   JAMAIS mis en cache ; seul le « squelette » de l'application (pages, scripts, icônes) l'est. */
const CACHE = 'dahira-shell-v4'
const SHELL = ['/', '/index.html', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png', '/favicon.png']

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())
  )
})

self.addEventListener('fetch', (e) => {
  const req = e.request
  const url = new URL(req.url)
  if (req.method !== 'GET' || url.origin !== self.location.origin) return // API (autre domaine), POST, etc. : réseau direct
  if (url.pathname.startsWith('/api')) return

  if (req.mode === 'navigate') { // pages : réseau d'abord, squelette en secours hors connexion
    e.respondWith(fetch(req).catch(() => caches.match('/index.html')))
    return
  }
  // fichiers de l'application (scripts/styles « hachés », icônes) : cache d'abord, puis réseau
  e.respondWith(
    caches.match(req).then((hit) => hit || fetch(req).then((res) => {
      if (res.ok && (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/'))) {
        const copy = res.clone()
        caches.open(CACHE).then((c) => c.put(req, copy))
      }
      return res
    }))
  )
})
