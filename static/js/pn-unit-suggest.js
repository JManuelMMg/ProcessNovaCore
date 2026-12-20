/* Producto nuevo: al elegir una categoría se preselecciona la unidad que sugiere.
   Solo mientras la persona no haya tocado el selector de unidad. */
(function () {
    'use strict';

    function unitToSuggest(state) {
        if (state.touched || !state.categoryUnit) return null;
        return state.available.indexOf(state.categoryUnit) === -1 ? null : state.categoryUnit;
    }

    function bind(doc) {
        // El atributo solo está en el alta: al editar no se sugiere nada.
        if (!doc.querySelector('[data-suggest-unit]')) return;
        const category = doc.getElementById('id_category');
        const unit = doc.getElementById('id_base_unit');
        if (!category || !unit) return;

        let touched = false;
        unit.addEventListener('change', () => { touched = true; });
        // Asignar `value` por código no dispara `change`, así que no cuenta como tocado.
        category.addEventListener('change', () => {
            const option = category.options[category.selectedIndex];
            const next = unitToSuggest({
                categoryUnit: option && option.dataset.unit,
                touched,
                available: Array.from(unit.options, (item) => item.value),
            });
            if (next) unit.value = next;
        });
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = { unitToSuggest };
    } else {
        bind(document);
    }
})();
