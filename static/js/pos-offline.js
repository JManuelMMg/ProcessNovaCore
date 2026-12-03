const DB_NAME = 'processnova-pos';
const DB_VERSION = 1;
// La caja espera su turno detrás de estas peticiones: no pueden quedarse sin límite.
const CATALOG_TIMEOUT = 20000;
const SYNC_TIMEOUT = 30000;

function timeoutSignal(milliseconds) {
  return typeof AbortSignal !== 'undefined' && AbortSignal.timeout
    ? AbortSignal.timeout(milliseconds) : undefined;
}

function openDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = (e) => {
      const db = e.target.result;
      if (!db.objectStoreNames.contains('products')) {
        db.createObjectStore('products', { keyPath: 'id' });
      }
      if (!db.objectStoreNames.contains('pendingSales')) {
        db.createObjectStore('pendingSales', { keyPath: 'offline_id' });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

// Se resuelve cuando lo escrito ya quedó guardado.
function committed(tx, value) {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve(value);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

async function cacheProducts(products) {
  const db = await openDB();
  const tx = db.transaction('products', 'readwrite');
  const store = tx.objectStore('products');
  store.clear();
  products.forEach((p) => store.put(p));
  return committed(tx);
}

async function getCachedProducts() {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('products', 'readonly');
    const req = tx.objectStore('products').getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

async function queueOfflineSale(saleData) {
  const db = await openDB();
  const offlineId = `offline_${Date.now()}_${Math.random().toString(36).slice(2)}`;
  const tx = db.transaction('pendingSales', 'readwrite');
  tx.objectStore('pendingSales').add({
    ...saleData,
    offline_id: offlineId,
    created_at: new Date().toISOString(),
  });
  return committed(tx, offlineId);
}

async function getPendingSales() {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('pendingSales', 'readonly');
    const req = tx.objectStore('pendingSales').getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

async function removePendingSale(offlineId) {
  const db = await openDB();
  const tx = db.transaction('pendingSales', 'readwrite');
  tx.objectStore('pendingSales').delete(offlineId);
  return committed(tx);
}

// Anota por qué no se registró una venta, si todavía está en la cola.
async function markPendingSale(offlineId, message) {
  const db = await openDB();
  const tx = db.transaction('pendingSales', 'readwrite');
  const store = tx.objectStore('pendingSales');
  const req = store.get(offlineId);
  req.onsuccess = () => {
    if (req.result) store.put({ ...req.result, last_error: message });
  };
  return committed(tx);
}

async function fetchAndCacheProducts(csrfToken) {
  const res = await fetch('/sales/api/products-cache/', {
    headers: { 'X-CSRFToken': csrfToken },
    signal: timeoutSignal(CATALOG_TIMEOUT),
  });
  // Ante cualquier fallo se lanza: quien llama sigue con el catálogo guardado.
  if (!res.ok) throw new Error('No se pudo actualizar el catálogo.');
  const data = await res.json();
  if (!Array.isArray(data.products)) throw new Error('No se pudo actualizar el catálogo.');
  try {
    await cacheProducts(data.products);
  } catch (error) {
    console.warn('No se pudo guardar el catálogo:', error);
  }
  return data.products;
}

// Petición necesaria para enviar las pendientes. Si falla, lanza el motivo para el cajero.
async function askServer(url, options, isExpected) {
  let res;
  try {
    res = await fetch(url, options);
  } catch (error) {
    throw new Error('Sin respuesta del servidor: las ventas siguen guardadas.');
  }
  let data = null;
  try {
    data = await res.json();
  } catch (error) {
    data = null;
  }
  if (!res.ok || !data || !isExpected(data)) {
    if (data && data.error) throw new Error(data.error);
    throw new Error(res.redirected || res.status === 403
      ? 'Vuelve a iniciar sesión para enviar las ventas pendientes.'
      : 'El servidor no pudo recibir las ventas pendientes.');
  }
  return data;
}

// Envía las ventas pendientes. Solo se borran las que el servidor confirma.
// El servidor registra cada venta en su sucursal activa: solo se envían las cobradas en
// ella (branch_id), y ese branch_id viaja para que el servidor lo compruebe: otra pestaña
// pudo cambiar la sucursal después de preguntar. Las de la caja anterior no la indican y
// se envían si acceptsUnassigned(venta, sucursalActiva) lo permite.
async function syncPendingSales(csrfToken, { acceptsUnassigned = () => true } = {}) {
  const pending = await getPendingSales();
  if (!pending.length) return { results: [] };
  // Se pregunta al servidor: otra pestaña pudo cambiar la sucursal de la sesión.
  const { branch_id: activeBranchId } = await askServer('/sales/api/products-cache/', {
    headers: { 'X-CSRFToken': csrfToken },
    signal: timeoutSignal(CATALOG_TIMEOUT),
  }, (data) => data.branch_id !== undefined);
  const sendable = pending.filter((sale) => (sale.branch_id === undefined
    ? acceptsUnassigned(sale, activeBranchId)
    : sale.branch_id === activeBranchId));
  if (!sendable.length) return { results: [], activeBranchId };
  const data = await askServer('/sales/api/sync-offline/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
    // Lo que solo usa la caja no se envía; la sucursal sí.
    body: JSON.stringify({
      sales: sendable.map(({ last_error, branch_name, ...sale }) => sale),
    }),
    signal: timeoutSignal(SYNC_TIMEOUT),
  }, (answer) => Array.isArray(answer.results));
  for (const result of data.results) {
    if (!result.offline_id) continue;
    if (result.success) {
      await removePendingSale(result.offline_id);
    } else {
      await markPendingSale(result.offline_id, result.error || 'No se pudo registrar la venta.');
    }
  }
  return { ...data, activeBranchId };
}

function updateOnlineStatus() {
  const el = document.getElementById('offline-status');
  if (!el) return;
  if (navigator.onLine) {
    el.textContent = '● En línea';
    el.className = 'text-xs px-2 py-1 rounded-full bg-green-100 text-green-800';
  } else {
    el.textContent = '● Sin conexión — modo offline';
    el.className = 'text-xs px-2 py-1 rounded-full bg-yellow-100 text-yellow-800';
  }
}

window.PosOffline = {
  openDB,
  cacheProducts,
  getCachedProducts,
  queueOfflineSale,
  getPendingSales,
  fetchAndCacheProducts,
  syncPendingSales,
  updateOnlineStatus,
};
