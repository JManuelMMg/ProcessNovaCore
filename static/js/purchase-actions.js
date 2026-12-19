/*
 * Botones de Compras: `data-confirm` pregunta antes de enviar y un formulario
 * `data-single` se envía una sola vez aunque se toque dos veces.
 */
(() => {
    'use strict';
    document.querySelectorAll('[data-confirm]').forEach(button => button.addEventListener('click', event => {
        if (!confirm(button.dataset.confirm)) event.preventDefault();
    }));
    const single = document.querySelectorAll('form[data-single]');
    single.forEach(form => form.addEventListener('submit', event => {
        if (form.dataset.sent) event.preventDefault();
        form.dataset.sent = '1';
    }));
    window.addEventListener('pageshow', () => single.forEach(form => delete form.dataset.sent));
})();
