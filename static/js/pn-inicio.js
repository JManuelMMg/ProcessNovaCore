// La portada en movimiento. Sin librerías; sin JavaScript la página se lee completa.
(() => {
const root = document.documentElement;
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const $ = id => document.getElementById(id);
root.classList.add('js');

// En el teléfono, el menú se cierra al elegir, al tocar fuera o con Escape.
const menu = $('menu');
document.addEventListener('click', event => {
  if (event.target.closest('#menu a') || !menu.contains(event.target)) menu.open = false;
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') menu.open = false;
});

// La captura se endereza y la frase se enciende conforme se baja.
const shot = $('shot');
const statement = $('statement');
const words = [...statement.querySelectorAll('span')];
function paintText() {
  const tilt = still ? 0 : clamp(shot.getBoundingClientRect().top / innerHeight, 0, 1);
  shot.style.transform = `rotateX(${tilt * 22}deg) scale(${1 - tilt * .07})`;
  const box = statement.getBoundingClientRect();
  const lit = still ? words.length : Math.round(clamp((innerHeight * .8 - box.top - 90) / (box.height * .55), 0, 1) * words.length);
  words.forEach((word, i) => word.classList.toggle('lit', i < lit));
}

// Los giros, como el dial de una báscula.
const zone = $('giros');
const arc = zone.querySelector('.arc');
const ticks = $('ticks');
const giros = [...zone.querySelectorAll('.giro-list li')];
const sale = $('sale');
let shown = -1;
function paintDial() {
  const box = zone.getBoundingClientRect();
  const at = clamp(-box.top / (box.height - innerHeight), 0, 1) * (giros.length - 1);
  const radius = parseFloat(getComputedStyle(arc.parentElement).getPropertyValue('--r'));
  const narrow = innerWidth < 861;
  const step = narrow ? 27 : 21;
  giros.forEach((giro, i) => {
    const angle = (i - at) * step;
    const rad = angle * Math.PI / 180;
    giro.style.transform = `translate(${Math.sin(rad) * (radius - 46)}px, ${radius - Math.cos(rad) * (radius - 46)}px) rotate(${angle}deg) translate(-50%, 0)`;
    giro.style.opacity = clamp(1 - Math.abs(angle) / (narrow ? 36 : 48), 0, 1);
    giro.classList.toggle('now', Math.abs(angle) <= step / 2);
  });
  ticks.style.transformOrigin = '520px 520px';
  ticks.style.transform = `rotate(${-at * step}deg)`;
  const index = Math.round(at);
  if (index === shown) return;
  shown = index;
  const data = giros[index].dataset;
  $('sale-product').textContent = data.product;
  $('sale-how').textContent = `Se vende ${data.how}`;
  $('sale-total').textContent = data.total;
  $('sale-qty').textContent = data.qty;
  sale.classList.remove('pop');
  void sale.offsetWidth;
  sale.classList.add('pop');
}

const seen = new IntersectionObserver(entries => entries.forEach(entry => {
  if (!entry.isIntersecting) return;
  entry.target.classList.add('seen');
  seen.unobserve(entry.target);
}), { threshold: .15 });
document.querySelectorAll('.reveal').forEach(el => seen.observe(el));

const steps = [...document.querySelectorAll('.step')];
const screens = [...document.querySelectorAll('.stage .screen')];
const spy = new IntersectionObserver(entries => entries.forEach(entry => {
  if (!entry.isIntersecting) return;
  const index = steps.indexOf(entry.target);
  steps.forEach((s, i) => s.classList.toggle('on', i === index));
  screens.forEach((s, i) => s.classList.toggle('on', i === index));
}), { rootMargin: '-49% 0px -49% 0px' });
steps.forEach(s => spy.observe(s));
steps[0].classList.add('on');

// La pregunta a Nova se escribe sola la primera vez que se ve.
const ask = $('ask');
const question = ask.textContent;
if (!still) {
  ask.textContent = '';
  const typing = new IntersectionObserver(entries => {
    if (!entries[0].isIntersecting) return;
    typing.disconnect();
    let n = 0;
    const timer = setInterval(() => {
      ask.textContent = question.slice(0, ++n);
      if (n >= question.length) clearInterval(timer);
    }, 42);
  }, { threshold: .6 });
  typing.observe(ask);
}

// Nova acompaña: empieza grande sobre el título y baja a la esquina de cada sección.
const nova = $('nova');
const bubble = $('nova-bubble');
const slot = $('nova-slot');
const sections = [...document.querySelectorAll('[data-nova]')];
const spot = { x: 0, y: 0, s: 1 };
let current = -1, muted = false, hideTimer = 0, placed = false;
nova.hidden = false;

function speak(index) {
  current = index;
  $('nova-text').textContent = sections[index].dataset.nova;
  nova.classList.toggle('left', sections[index].dataset.side === 'left');
  bubble.classList.toggle('off', muted);
  clearTimeout(hideTimer);
  // El globo se quita solo para no tapar la página; el de la entrada se queda, salvo en pantallas angostas.
  if (index || innerWidth < 861) hideTimer = setTimeout(() => bubble.classList.add('off'), 5000);
}

function follow() {
  let index = 0;
  sections.forEach((section, i) => { if (section.getBoundingClientRect().top < innerHeight * .55) index = i; });
  if (index !== current) speak(index);

  const narrow = innerWidth < 861;
  const travel = clamp(scrollY / 380, 0, 1);
  const home = slot.getBoundingClientRect();
  const size = narrow ? .4 : .55;
  const margin = narrow ? 46 : 74;
  const cookies = $('pn-cookies');
  const lift = cookies && !cookies.hidden ? cookies.offsetHeight + 16 : 0;
  const cornerX = sections[index].dataset.side === 'left' ? margin : root.clientWidth - margin;
  const cornerY = innerHeight - margin - lift;
  const big = narrow ? .7 : 1;
  const x = home.left + home.width / 2 + (cornerX - home.left - home.width / 2) * travel;
  const y = home.top + home.height / 2 + (cornerY - home.top - home.height / 2) * travel;
  const s = big + (size - big) * travel;
  const ease = still || !placed ? 1 : .14;
  placed = true;
  spot.x += (x - spot.x) * ease;
  spot.y += (y - spot.y) * ease;
  spot.s += (s - spot.s) * ease;
  nova.style.transform = `translate(${spot.x}px, ${spot.y}px)`;
  nova.style.setProperty('--s', spot.s);
  nova.classList.toggle('top', travel < .35);
}

addEventListener('pointermove', event => {
  if (still) return;
  nova.style.setProperty('--ex', `${clamp((event.clientX - spot.x) / 60, -8, 8)}px`);
  nova.style.setProperty('--ey', `${clamp((event.clientY - spot.y) / 60, -6, 6)}px`);
}, { passive: true });
$('nova-x').addEventListener('click', () => { muted = true; bubble.classList.add('off'); });
$('nova-orb').addEventListener('click', () => {
  muted = false;
  const next = sections[(current + 1) % sections.length];
  next.scrollIntoView({ behavior: still ? 'auto' : 'smooth' });
});

function frame() {
  paintText();
  paintDial();
  follow();
  requestAnimationFrame(frame);
}
frame();
})();
