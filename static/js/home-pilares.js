/* static/js/home-pilares.js — abas (computador) e sanfona (celular) da seção de pilares da home do professor.
   Sem este script, todos os pilares aparecem abertos (o HTML funciona sozinho). */
(function () {
    'use strict';
    var secao = document.querySelector('[data-hp]');
    if (!secao) return;

    var abas = [].slice.call(secao.querySelectorAll('[data-hp-aba]'));
    var paineis = [].slice.call(secao.querySelectorAll('[data-hp-painel]'));
    var gatilhos = [].slice.call(secao.querySelectorAll('[data-hp-sanfona]'));
    var listaAbas = secao.querySelector('[data-hp-abas]');
    var telaGrande = window.matchMedia('(min-width: 900px)');
    var atual = '1';
    var abertos = { '1': true };   // celular: começa com o primeiro pilar aberto

    secao.classList.add('hp-js');

    function conteudo(n) { return document.getElementById('hp-conteudo-' + n); }

    // ---------- Computador: abas ----------
    function modoAbas() {
        listaAbas.setAttribute('role', 'tablist');
        listaAbas.setAttribute('aria-orientation', 'vertical');
        abas.forEach(function (aba) {
            var n = aba.dataset.hpAba, sel = n === atual;
            aba.setAttribute('role', 'tab');
            aba.setAttribute('aria-controls', 'hp-painel-' + n);
            aba.setAttribute('aria-selected', sel ? 'true' : 'false');
            aba.tabIndex = sel ? 0 : -1;
        });
        paineis.forEach(function (p) {
            var n = p.dataset.hpPainel;
            p.setAttribute('role', 'tabpanel');
            p.setAttribute('aria-labelledby', 'hp-aba-' + n);
            p.tabIndex = 0;
            p.classList.toggle('hp-ativo', n === atual);
            conteudo(n).hidden = false;
        });
    }

    function selecionar(n, focar) {
        atual = n;
        abertos = {}; abertos[n] = true;   // ao reduzir a tela, a sanfona abre no mesmo pilar
        modoAbas();
        if (focar) secao.querySelector('[data-hp-aba="' + n + '"]').focus();
    }

    abas.forEach(function (aba, i) {
        aba.addEventListener('click', function () { selecionar(aba.dataset.hpAba, false); });
        aba.addEventListener('keydown', function (e) {
            var alvo = null;
            if (e.key === 'ArrowDown' || e.key === 'ArrowRight') alvo = abas[(i + 1) % abas.length];
            else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') alvo = abas[(i - 1 + abas.length) % abas.length];
            else if (e.key === 'Home') alvo = abas[0];
            else if (e.key === 'End') alvo = abas[abas.length - 1];
            if (alvo) { e.preventDefault(); selecionar(alvo.dataset.hpAba, true); }
        });
    });

    // ---------- Celular: sanfona ----------
    function modoSanfona() {
        listaAbas.removeAttribute('role');
        listaAbas.removeAttribute('aria-orientation');
        abas.forEach(function (aba) {
            ['role', 'aria-controls', 'aria-selected'].forEach(function (a) { aba.removeAttribute(a); });
            aba.removeAttribute('tabindex');
        });
        paineis.forEach(function (p) {
            ['role', 'aria-labelledby', 'tabindex'].forEach(function (a) { p.removeAttribute(a); });
            p.classList.remove('hp-ativo');
        });
        gatilhos.forEach(function (b) {
            var n = b.dataset.hpSanfona, aberto = !!abertos[n];
            b.setAttribute('aria-expanded', aberto ? 'true' : 'false');
            conteudo(n).hidden = !aberto;
        });
    }

    gatilhos.forEach(function (b) {
        b.addEventListener('click', function () {
            var n = b.dataset.hpSanfona;
            abertos[n] = b.getAttribute('aria-expanded') !== 'true';
            if (abertos[n]) atual = n;
            modoSanfona();
        });
    });

    function aplicar() { if (telaGrande.matches) modoAbas(); else modoSanfona(); }
    if (telaGrande.addEventListener) telaGrande.addEventListener('change', aplicar);
    else telaGrande.addListener(aplicar);
    aplicar();
})();
