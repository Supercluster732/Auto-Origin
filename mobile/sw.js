const prefix = 'molar:' + self.registration.scope + ':'
const cacheName = prefix + 'BUILD_ID'
self.addEventListener('install', event => {
  event.waitUntil(caches.open(cacheName).then(cache =>
    cache.addAll(['./index.html', './manifest.webmanifest', './180.png', './192.png', './512.png'])
  ))
})
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(key => key.startsWith(prefix) && key !== cacheName).map(key => caches.delete(key))
  )).then(() => self.clients.claim()))
})
self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return
  const key = event.request.url === self.registration.scope ? './index.html' : event.request
  event.respondWith(caches.open(cacheName).then(cache => cache.match(key))
    .then(hit => hit || fetch(event.request)))
})
