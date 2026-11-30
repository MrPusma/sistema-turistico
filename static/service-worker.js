const CACHE_NAME = "turismo-peru-v2-asistente";

const ARCHIVOS_INICIALES = [
    "/static/icons/icon-192.png",
    "/static/icons/icon-512.png"
];

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => {
            return cache.addAll(ARCHIVOS_INICIALES);
        })
    );

    self.skipWaiting();
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((nombres) => {
            return Promise.all(
                nombres
                    .filter((nombre) => nombre !== CACHE_NAME)
                    .map((nombre) => caches.delete(nombre))
            );
        })
    );

    self.clients.claim();
});

self.addEventListener("fetch", (event) => {
    const url = new URL(event.request.url);

    // Solo guardar recursos estáticos; nunca páginas con sesiones o datos personales.
    if (
        event.request.method === "GET" &&
        url.origin === self.location.origin &&
        url.pathname.startsWith("/static/")
    ) {
        event.respondWith(
            caches.match(event.request).then((respuesta) => {
                return respuesta || fetch(event.request).then((respuestaRed) => {
                    if (respuestaRed.ok) {
                        const copia = respuestaRed.clone();

                        caches.open(CACHE_NAME).then((cache) => {
                            cache.put(event.request, copia);
                        });
                    }

                    return respuestaRed;
                });
            })
        );
    }
});