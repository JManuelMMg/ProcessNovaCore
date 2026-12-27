// Aviso de cookies: se muestra hasta que la persona lo cierra en este equipo.
(function () {
  const box = document.getElementById('pn-cookies');
  let seen = false;
  try { seen = localStorage.getItem('pn-cookies') === '1'; } catch (e) { /* sin almacenamiento */ }
  if (!box || seen) return;
  box.style.display = 'flex';
  box.hidden = false;
  box.querySelector('button').addEventListener('click', function () {
    box.hidden = true;
    box.style.display = 'none';
    try { localStorage.setItem('pn-cookies', '1'); } catch (e) { /* sin almacenamiento */ }
  });
})();
