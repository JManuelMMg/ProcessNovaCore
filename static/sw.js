const CACHE_NAME = 'processnova-pos-v12';
const POS_URL = '/sales/pos/';
const OFFLINE_URLS = [
  POS_URL,
  '/static/js/barcode-scanner.js',
  '/static/vendor/barcode-detector/ponyfill.js',
  '/static/vendor/barcode-detector/zxing_reader.wasm',
  '/static/js/pos-math.js',
  '/static/js/pos-cart.js',
  '/static/js/pos-offline.js',
  '/static/js/pos-ticket.js',
  '/static/js/pn-ui.js',
  '/static/js/pn-app.js',
  '/static/js/pn-update.js',
  '/static/js/pos-keypad.js',
  '/static/js/pos-scale.js',
];
// Los de otros dominios, escritos como llegan en una petición.
const THIRD_PARTY_URLS = OFFLINE_URLS
  .filter((url) => url.startsWith('http'))
  .map((url) => new URL(url).href);

// Una página de entrada (redirigida) nunca debe quedar en el lugar de lo pedido.
function isStorable(response) {
  return response.type === 'opaque' || (response.ok && !response.redirected);
}

// Cada archivo se guarda por separado: que uno falle no deja sin los demás.
async function store(cache, url) {
  try {
    // Otros dominios no siempre permiten CORS: se guardan como respuesta opaca.
    const options = url.startsWith('http') ? { mode: 'no-cors' } : { cache: 'reload' };
    const response = await fetch(new Request(url, options));
    if (isStorable(response)) await cache.put(url, response);
  } catch (error) {
    console.warn('No se pudo guardar para uso sin conexión:', url, error);
  }
}

// La hoja de estilos y las imágenes llevan un hash en producción: sus nombres salen de la caja.
async function namedByRegister(cache) {
  const page = await cache.match(POS_URL);
  if (!page) return [];
  const html = await page.clone().text();
  const found = [...html.matchAll(/(?:href|src)="(\/static\/[^"]+)"/g)].map((match) => match[1]);
  return [...new Set(found)].filter((url) => !OFFLINE_URLS.includes(url));
}

async function precache() {
  const cache = await caches.open(CACHE_NAME);
  await Promise.all(OFFLINE_URLS.map((url) => store(cache, url)));
  const named = await namedByRegister(cache);
  await Promise.all(named.map((url) => store(cache, url)));
}

self.addEventListener('install', (event) => {
  event.waitUntil(precache());
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

async function fromCache(request) {
  // La página se guarda con "Vary: Cookie": sin conexión sirve la que haya.
  const cached = await caches.match(request, { ignoreVary: true });
  if (cached) return cached;
  // La caja solo sustituye a una página: un script o una consulta no deben recibir HTML.
  if (request.mode === 'navigate') {
    const page = await caches.match(POS_URL, { ignoreVary: true });
    if (page) return page;
  }
  return Response.error();
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  const sameOrigin = url.origin === self.location.origin;
  // Lo demás de otros dominios lo atiende el navegador.
  if (!sameOrigin && !THIRD_PARTY_URLS.includes(url.href)) return;
  const keep = !sameOrigin
    || url.pathname === POS_URL
    || url.pathname.startsWith('/static/');

  event.respondWith(
    fetch(request)
      .then((response) => {
        if (keep && isStorable(response)) {
          const clone = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
        }
        return response;
      })
      .catch(() => fromCache(request))
  );
});
