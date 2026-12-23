// sw.js — auto-destruction du service worker orphelin.
// Remplace l'ancien SW "network-first" qui cassait les requetes htmx
// en interceptant les redirections. Se desenregistre et purge ses
// caches des la prochaine visite, sur chaque appareil.

self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    try {
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => caches.delete(k)));
    } catch (e) { /* ignore */ }

    await self.registration.unregister();

    // Recharger les onglets ouverts pour repartir sur le reseau, sans SW.
    const clients = await self.clients.matchAll({ type: 'window' });
    for (const client of clients) {
      if ('navigate' in client) {
        try { client.navigate(client.url); } catch (e) { /* ignore */ }
      }
    }
  })());
});
