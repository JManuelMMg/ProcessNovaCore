/*
 * «Sin venir»: abre WhatsApp con el mensaje escrito y anota que se le escribió.
 * Sin JavaScript el formulario hace lo mismo desde el servidor (anota y redirige a WhatsApp).
 * WhatsApp se abre dentro del clic (si no, el navegador lo bloquea) y la nota se manda después.
 */
(() => {
    'use strict';
    const SENT = 'Escrito hoy. Queda anotado en su ficha y se esconde de esta lista 7 días.';
    const FAILED = 'Se abrió WhatsApp, pero no se pudo anotar. Revisa tu conexión y vuelve a intentarlo.';

    function show(form, kind, text) {
        const box = form.querySelector('[data-wa-result]');
        box.className = 'alert alert-' + kind + ' mt-3';
        box.textContent = text;
        box.hidden = false;
    }

    function countOneLess() {
        const badge = document.querySelector('[data-gone-count]');
        if (!badge) return;
        const left = Math.max(0, Number(badge.dataset.goneCount) - 1);
        badge.dataset.goneCount = String(left);
        badge.textContent = ' (' + left + ')';
        badge.hidden = left === 0;
    }

    document.querySelectorAll('form[data-wa-form]').forEach(form => {
        form.addEventListener('submit', event => {
            event.preventDefault();
            if (form.dataset.sent) return;
            form.dataset.sent = '1';
            const text = form.elements.message.value.trim();
            window.open(form.dataset.waBase + encodeURIComponent(text), '_blank', 'noopener');
            fetch(form.action, {
                method: 'POST',
                body: new FormData(form),
                credentials: 'same-origin',
                headers: {'X-Requested-With': 'fetch', 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value},
            }).then(response => response.ok ? response.json() : {ok: false}).then(result => {
                if (!result.ok) throw new Error('no se anotó');
                form.closest('[data-gone-card]').classList.add('dim');
                form.querySelector('details').hidden = true;
                show(form, 'success', SENT);
                countOneLess();
            }).catch(() => {
                delete form.dataset.sent;
                show(form, 'warning', FAILED);
            });
        });
    });
})();
