/* static/js/recursos-aula.js — "+ Adicionar" nas telas de vídeos, PDFs e links da aula.
 * Usa o bloco vazio do formset (<template> com __prefix__), e não uma cópia de um bloco já preenchido:
 * a cópia levava junto o id escondido do recurso salvo e acabava editando-o em vez de criar outro. */
(function () {
    'use strict';
    document.querySelectorAll('[data-ra-adicionar]').forEach(function (botao) {
        var prefixo = botao.dataset.prefixo;
        var total = document.getElementById('id_' + prefixo + '-TOTAL_FORMS');
        var maximo = document.getElementById('id_' + prefixo + '-MAX_NUM_FORMS');
        var modelo = document.getElementById(botao.dataset.modelo);
        var lista = document.getElementById(botao.dataset.lista);
        if (!total || !modelo || !lista) return;
        botao.addEventListener('click', function () {
            var n = parseInt(total.value, 10) || 0;
            if (maximo && n >= (parseInt(maximo.value, 10) || 1000)) return;
            lista.insertAdjacentHTML('beforeend', modelo.innerHTML.replace(/__prefix__/g, String(n)));
            total.value = n + 1;
            var novo = lista.lastElementChild, campo = novo && novo.querySelector('input[type="text"], input[type="url"]');
            if (novo && novo.scrollIntoView) novo.scrollIntoView({ behavior: 'smooth', block: 'center' });
            if (campo) campo.focus({ preventScroll: true });
        });
    });
})();
