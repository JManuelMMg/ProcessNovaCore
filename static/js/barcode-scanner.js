// Lector de códigos de barras y QR con la cámara. Lee la imagen completa de la cámara, no la
// miniatura de pantalla: con barras delgadas es la diferencia entre leer y no leer.
// Usa el lector del navegador si lo tiene (Android) y si no, el de static/vendor.
(function () {
  const FOLDER = '/static/vendor/barcode-detector/';
  const FORMATS = ['qr_code', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128', 'code_39', 'itf'];
  const PAUSE = 120;
  const PROBLEMS = {
    NotAllowedError: 'No hay permiso para usar la cámara. Actívalo en el navegador y vuelve a intentar.',
    NotFoundError: 'No se encontró una cámara en este equipo.',
    NotReadableError: 'La cámara está ocupada por otra aplicación.',
  };
  let detectorPromise = null;

  function addScript(src) {
    return new Promise(function (resolve, reject) {
      const script = document.createElement('script');
      script.src = src;
      script.onload = resolve;
      script.onerror = function () {
        script.remove();
        reject(new Error('No se pudo cargar el lector. Revisa tu conexión.'));
      };
      document.head.appendChild(script);
    });
  }

  async function createDetector() {
    if (window.BarcodeDetector) {
      const supported = await window.BarcodeDetector.getSupportedFormats();
      if (FORMATS.every(format => supported.includes(format))) {
        return new window.BarcodeDetector({ formats: FORMATS });
      }
    }
    await addScript(FOLDER + 'ponyfill.js');
    const api = window.BarcodeDetectionAPI;
    // El lector se sirve desde aquí mismo; sin esto lo pediría a un sitio externo.
    await api.prepareZXingModule({
      overrides: { locateFile: (name, prefix) => name.endsWith('.wasm') ? FOLDER + name : prefix + name },
      fireImmediately: true,
    });
    return new api.BarcodeDetector({ formats: FORMATS });
  }

  function loadLibrary() {
    if (!detectorPromise) {
      detectorPromise = createDetector().catch(function (error) {
        detectorPromise = null;  // Sin señal ahora no impide intentarlo después.
        throw error;
      });
    }
    return detectorPromise;
  }

  async function openCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error('El navegador no permite usar la cámara aquí.');
    }
    try {
      return await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
      });
    } catch (error) {
      throw new Error(PROBLEMS[error.name] || 'No se pudo abrir la cámara.');
    }
  }

  // Un UPC-A se reporta a veces como EAN-13 con un cero delante. Se guarda como lo teclea
  // un lector de mano: sus 12 dígitos.
  function readCode(found) {
    const code = found.rawValue;
    const upc = (found.format === 'upc_a' || found.format === 'ean_13') && /^0\d{12}$/.test(code);
    return upc ? code.slice(1) : code;
  }

  async function start(elementId, onSuccess) {
    const detector = await loadLibrary();
    const stream = await openCamera();
    const video = document.createElement('video');
    video.muted = true;
    video.playsInline = true;
    video.srcObject = stream;
    video.style.cssText = 'display:block;width:100%';
    const holder = document.getElementById(elementId);
    holder.replaceChildren(video);
    const session = { active: true, stream: stream, holder: holder };
    try {
      await video.play();
    } catch (error) {
      await stop(session);
      throw new Error('No se pudo mostrar la cámara.');
    }

    (async function read() {
      while (session.active) {
        try {
          const found = await detector.detect(video);
          if (session.active && found.length) await onSuccess(readCode(found[0]));
        } catch (error) {
          console.warn('Cuadro de cámara sin leer:', error);
        }
        await new Promise(resolve => setTimeout(resolve, PAUSE));
      }
    })();
    return session;
  }

  async function stop(session) {
    if (!session) return;
    session.active = false;
    session.stream.getTracks().forEach(track => track.stop());
    session.holder.replaceChildren();
  }

  window.ProcessNovaScanner = {
    loadLibrary: loadLibrary,
    start: start,
    stop: stop,
  };
})();
