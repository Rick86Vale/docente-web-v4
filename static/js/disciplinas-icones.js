/* Centro de ícones no formulário da disciplina: busca, filtro por área e prévia sobre o gradiente. */
(function () {
    'use strict';
    var centro = document.querySelector('[data-centro-icones]');
    if (!centro) return;
    var form = centro.closest('form');
    var sprite = centro.dataset.sprite;
    var busca = centro.querySelector('[data-busca-icone]');
    var filtros = [].slice.call(centro.querySelectorAll('[data-filtro]'));
    var icones = [].slice.call(centro.querySelectorAll('.dc-icone'));
    var grupos = [].slice.call(centro.querySelectorAll('[data-grupo]'));
    var nenhum = centro.querySelector('[data-nenhum]');
    var previaUse = document.querySelector('[data-previa-ic] use');
    var previaNome = document.querySelector('[data-previa-nome]');
    var previaIcone = document.querySelector('[data-previa-icone-nome]');
    var campoNome = form.querySelector('input[name=nome]');
    var categoria = '';

    function semAcento(t) { return t.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }

    function filtrar() {
        var termos = semAcento(busca.value.trim()).split(/\s+/).filter(Boolean), visiveis = 0;
        icones.forEach(function (el) {
            var ok = (!categoria || el.dataset.categoria === categoria) &&
                termos.every(function (t) { return el.dataset.busca.indexOf(t) >= 0; });
            el.hidden = !ok;
            if (ok) visiveis++;
        });
        grupos.forEach(function (g) { g.hidden = !g.querySelector('.dc-icone:not([hidden])'); });
        nenhum.hidden = visiveis > 0;
    }

    function atualizarPrevia() {
        var marcado = form.querySelector('input[name=icone]:checked');
        if (marcado && previaUse) {
            previaUse.setAttribute('href', sprite + '#ic-' + marcado.value);
            previaIcone.textContent = marcado.dataset.nome;
        }
        if (campoNome) previaNome.textContent = campoNome.value.trim() || 'Nome da disciplina';
    }

    filtros.forEach(function (b) {
        b.addEventListener('click', function () {
            categoria = b.dataset.filtro;
            filtros.forEach(function (x) { x.classList.toggle('ativo', x === b); x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
            filtrar();
        });
    });
    busca.addEventListener('input', filtrar);
    busca.addEventListener('keydown', function (e) { if (e.key === 'Enter') e.preventDefault(); });
    form.addEventListener('change', function (e) { if (e.target.name === 'icone') atualizarPrevia(); });
    if (campoNome) campoNome.addEventListener('input', atualizarPrevia);
    atualizarPrevia();
})();
