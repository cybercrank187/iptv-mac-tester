const CACHE_NAME = 'iptv-mac-tester-shell-v1';
const CACHE_PREFIX = 'iptv-mac-tester-shell-';
const SCOPE_URL = new URL(self.registration.scope);
const APP_SHELL_URLS = [
    new URL('./', SCOPE_URL).href,
    new URL('index.html', SCOPE_URL).href,
    new URL('style.css', SCOPE_URL).href,
    new URL('script.js', SCOPE_URL).href,
    new URL('azure-config.js', SCOPE_URL).href,
    new URL('manifest.webmanifest', SCOPE_URL).href,
    new URL('icons/icon-192.png', SCOPE_URL).href,
    new URL('icons/icon-512.png', SCOPE_URL).href,
    new URL('icons/icon-maskable-512.png', SCOPE_URL).href,
];
const CACHEABLE_ASSETS = new Set([
    'style.css',
    'script.js',
    'azure-config.js',
    'manifest.webmanifest',
    'icons/icon-192.png',
    'icons/icon-512.png',
    'icons/icon-maskable-512.png',
]);

self.addEventListener('install', event => {
    event.waitUntil(
        caches.open(CACHE_NAME)
            .then(cache => cache.addAll(APP_SHELL_URLS))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener('activate', event => {
    event.waitUntil((async () => {
        const cacheNames = await caches.keys();
        await Promise.all(cacheNames
            .filter(name => name.startsWith(CACHE_PREFIX) && name !== CACHE_NAME)
            .map(name => caches.delete(name)));
        await self.clients.claim();
    })());
});

self.addEventListener('fetch', event => {
    const request = event.request;
    if (request.method !== 'GET') return;

    const requestUrl = new URL(request.url);
    if (requestUrl.origin !== SCOPE_URL.origin || !requestUrl.pathname.startsWith(SCOPE_URL.pathname)) return;

    if (request.mode === 'navigate') {
        event.respondWith((async () => {
            try {
                const response = await fetch(request);
                if (response.ok) {
                    const cache = await caches.open(CACHE_NAME);
                    await cache.put(request, response.clone());
                }
                return response;
            } catch (error) {
                const fallback = await caches.match(new URL('index.html', SCOPE_URL).href);
                if (fallback) return fallback;
                throw error;
            }
        })());
        return;
    }

    const relativePath = requestUrl.pathname.slice(SCOPE_URL.pathname.length);
    if (!CACHEABLE_ASSETS.has(relativePath)) return;

    event.respondWith((async () => {
        const cache = await caches.open(CACHE_NAME);
        try {
            const response = await fetch(request);
            if (response.ok) await cache.put(request, response.clone());
            return response;
        } catch (error) {
            const fallback = await cache.match(request, { ignoreSearch: true });
            if (fallback) return fallback;
            throw error;
        }
    })());
});
