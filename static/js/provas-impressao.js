/* Folha de prova: troca do layout (Padrão / Duas colunas / Letra grande / Letra extragrande) com prévia ao vivo.
   A escolha fica na URL (?layout=duas) para reabrir igual; ?imprimir=1 abre a impressão direto. */
(function () {
    'use strict';
    var MODOS = ['padrao', 'duas', 'grande', 'extragrande'];
    var corpo = document.body;

    function aplicar(modo) {
        if (MODOS.indexOf(modo) < 0) modo = 'padrao';
        MODOS.forEach(function (m) { corpo.classList.toggle('modo-' + m, m === modo); });
        var url = new URL(window.location.href);
        url.searchParams.set('layout', modo);
        url.searchParams.delete('imprimir');
        history.replaceState(null, '', url);
        document.querySelectorAll('[data-preserva-layout]').forEach(function (a) {
            var u = new URL(a.href, window.location.href);
            u.searchParams.set('layout', modo);
            a.href = u.pathname + u.search;
        });
        try { localStorage.setItem('dw-prova-layout', modo); } catch (e) { /* sem armazenamento */ }
    }

    document.querySelectorAll('[data-modos] input').forEach(function (r) {
        r.addEventListener('change', function () { if (r.checked) aplicar(r.value); });
    });
    document.querySelectorAll('[data-imprimir]').forEach(function (b) {
        b.addEventListener('click', function () { window.print(); });
    });

    var params = new URLSearchParams(window.location.search);
    var inicial = params.get('layout');
    if (!inicial) {   // sem parâmetro: usa a última escolha do professor neste navegador
        try { inicial = localStorage.getItem('dw-prova-layout'); } catch (e) { inicial = null; }
        var radio = inicial && document.querySelector('[data-modos] input[value="' + inicial + '"]');
        if (radio) radio.checked = true;
    }
    var marcado = document.querySelector('[data-modos] input:checked');
    aplicar(marcado ? marcado.value : 'padrao');

    if (params.get('imprimir') === '1') {
        window.addEventListener('load', function () { setTimeout(function () { window.print(); }, 300); });
    }
})();
