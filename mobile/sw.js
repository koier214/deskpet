const cacheName = 'deskpet-mobile-1'
const files = ['./index.html','./icon.svg','./manifest.webmanifest']
self.addEventListener('install',event=>{
  event.waitUntil(caches.open(cacheName).then(cache=>cache.addAll(files)))
})
self.addEventListener('fetch',event=>{
  if(event.request.method==='GET' && files.some(f=>new URL(f,self.location).href===event.request.url)){
    event.respondWith(caches.open(cacheName).then(cache=>cache.match(event.request))
      .then(hit=>hit || fetch(event.request)))
  }
})
