self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()));
self.addEventListener('push',event=>{
 event.waitUntil((async()=>{
   const msg=event.data.json();
   const cache=await caches.open('rankfolio-delivered-v1');
   const key=new URL('/_signal/'+encodeURIComponent(msg.id),self.location.origin);
   if(await cache.match(key))return;
   await self.registration.showNotification(msg.title,{body:msg.body,tag:msg.id,icon:'/rankfolio-192.png',data:{symbol:msg.symbol}});
   await cache.put(key,new Response(String(Date.now())));
   const keys=await cache.keys();
   for(const old of keys.slice(0,Math.max(0,keys.length-512)))await cache.delete(old);
 })());
});
self.addEventListener('notificationclick',e=>{
 e.notification.close();
 const digest=e.notification.tag.match(/^technical-digest\/(\d+)$/);
 const symbol=encodeURIComponent(e.notification.data?.symbol||'');
 const entry=e.notification.tag.startsWith('entry-confirmed/');
 const target=digest?'/#technical-grade-changes/'+digest[1]:entry&&symbol?'/#technical-grade-changes/stock/'+symbol:'/#'+symbol;
 e.waitUntil(clients.openWindow(target));
});
