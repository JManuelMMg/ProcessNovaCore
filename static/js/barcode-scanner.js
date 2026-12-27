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
  const LENS_KEY = 'pn-camera', ZOOM_KEY = 'pn-camera-zoom';
  const BACK = /back|rear|environment|trase|posterior/i;
  let detectorPromise = null;

  function remembered(key) {
    try { return localStorage.getItem(key); } catch (error) { return null; }
  }

  function remember(key, value) {
    try { localStorage.setItem(key, value); } catch (error) { /* Sin almacenamiento no se recuerda. */ }
  }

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

  async function openCamera(deviceId) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error('El navegador no permite usar la cámara aquí.');
    }
    const size = { width: { ideal: 1920 }, height: { ideal: 1080 } };
    const back = { facingMode: { ideal: 'environment' } };
    try {
      if (deviceId) {
        try {
          return await navigator.mediaDevices.getUserMedia({ audio: false, video: { deviceId: { exact: deviceId }, ...size } });
        } catch (error) {
          console.warn('La cámara elegida ya no está:', error);
        }
      }
      return await navigator.mediaDevices.getUserMedia({ audio: false, video: { ...back, ...size } });
    } catch (error) {
      throw new Error(PROBLEMS[error.name] || 'No se pudo abrir la cámara.');
    }
  }

  // Lo que cada teléfono deja ajustar varía: cada ajuste se intenta y, si no se puede, se sigue.
  async function adjust(track, setting) {
    try {
      await track.applyConstraints({ advanced: [setting] });
      return true;
    } catch (error) {
      console.warn('La cámara no aceptó el ajuste:', setting, error);
      return false;
    }
  }

  function control(label, onClick) {
    const button = document.createElement('button');
    button.type = 'button';  // Dentro de un formulario no debe guardarlo.
    button.className = 'min-h-11 min-w-11 rounded-lg bg-slate-900/80 px-3 text-sm font-semibold text-white aria-pressed:bg-brand-600';
    button.textContent = label;
    button.addEventListener('click', onClick);
    return button;
  }

  async function backCameras() {
    if (!navigator.mediaDevices.enumerateDevices) return [];
    const all = await navigator.mediaDevices.enumerateDevices();
    return all.filter(device => device.kind === 'videoinput' && BACK.test(device.label));
  }

  // Enfoque continuo y los botones que este teléfono admita.
  async function prepare(session, bar) {
    const track = session.stream.getVideoTracks()[0];
    const can = track.getCapabilities ? track.getCapabilities() : {};
    const modes = can.focusMode || [];
    if (modes.includes('continuous')) await adjust(track, { focusMode: 'continuous' });
    bar.replaceChildren();

    if (can.zoom && can.zoom.max >= 2) {
      const levels = [1, 2, 3].filter(level => level >= can.zoom.min && level <= can.zoom.max);
      const buttons = levels.map(level => control(level + 'x', () => zoom(level)));
      async function zoom(level) {
        if (!await adjust(track, { zoom: level })) return;
        remember(ZOOM_KEY, level);
        buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(levels[i] === level)));
      }
      bar.append(...buttons);
      // Con 2x el código se ve grande sin pegar el celular, que es cuando se desenfoca.
      const saved = Number(remembered(ZOOM_KEY));
      await zoom(levels.includes(saved) ? saved : 2);
    }

    if (can.torch) {
      let on = false;
      const light = control('Luz', async () => {
        if (!await adjust(track, { torch: !on })) return;
        on = !on;
        light.setAttribute('aria-pressed', String(on));
      });
      bar.append(light);
    }

    const lenses = await backCameras();
    if (lenses.length > 1) {
      bar.append(control('Cambiar lente', () => switchLens(session, bar, lenses)));
    }

    session.focus = async function () {
      if (modes.includes('single-shot')) {
        await adjust(track, { focusMode: 'single-shot' });
      } else if (modes.includes('continuous') && modes.includes('manual')) {
        await adjust(track, { focusMode: 'manual' });
      } else {
        return;
      }
      if (modes.includes('continuous')) {
        setTimeout(() => adjust(track, { focusMode: 'continuous' }), 800);
      }
    };
  }

  // Muchos celulares traen varios lentes atrás y alguno no enfoca de cerca.
  async function switchLens(session, bar, lenses) {
    if (session.switching) return;
    session.switching = true;
    const current = session.stream.getVideoTracks()[0].getSettings().deviceId;
    const next = lenses[(lenses.findIndex(lens => lens.deviceId === current) + 1) % lenses.length];
    try {
      session.stream.getTracks().forEach(track => track.stop());
      const stream = await openCamera(next.deviceId);
      if (!session.active) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      session.stream = stream;
      session.video.srcObject = stream;
      await session.video.play();
      await prepare(session, bar);
      remember(LENS_KEY, next.deviceId);
    } catch (error) {
      console.warn('No se pudo cambiar de lente:', error);
    } finally {
      session.switching = false;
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
    const stream = await openCamera(remembered(LENS_KEY));
    const video = document.createElement('video');
    video.muted = true;
    video.playsInline = true;
    video.srcObject = stream;
    // El recorte es solo de la vista: el lector sigue recibiendo la imagen completa.
    video.className = 'block max-h-48 min-h-40 w-full object-cover';
    const holder = document.getElementById(elementId);
    const frame = document.createElement('div');
    const hint = document.createElement('p');
    hint.className = 'bg-slate-900 px-2 py-1 text-center text-xs text-white';
    hint.textContent = '¿Borroso? Aleja un poco el celular o toca la imagen.';
    const bar = document.createElement('div');
    bar.className = 'flex flex-wrap justify-center gap-2 bg-slate-900 p-2 empty:hidden';
    frame.append(hint, video, bar);
    holder.replaceChildren(frame);
    const session = { active: true, stream: stream, holder: holder, video: video };
    video.addEventListener('click', () => session.focus && session.focus());
    try {
      await video.play();
    } catch (error) {
      await stop(session);
      throw new Error('No se pudo mostrar la cámara.');
    }
    await prepare(session, bar).catch(error => console.warn('Sin controles de cámara:', error));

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
