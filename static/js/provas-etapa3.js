/* Etapa 3: monta o endereço de impressão com as opções escolhidas e mostra a prévia ao vivo. */
(function () {
    'use strict';
    var raiz = document.getElementById('etapa3');
    if (!raiz) return;
    var form = raiz.querySelector('form');
    var previa = raiz.querySelector('[data-previa]'), moldura = raiz.querySelector('[data-moldura]');
    var token = form.querySelector('input[name=csrfmiddlewaretoken]').value;
    var LARGURA = 860;   // largura da página de impressão (A4 + margens) usada na escala da prévia

    try {   // último layout escolhido pelo professor
        var salvo = localStorage.getItem('dw-prova-layout');
        var r = salvo && form.querySelector('input[name=layout][value="' + salvo + '"]');
        if (r) r.checked = true;
    } catch (e) { /* ok */ }

    function valor(nome) { var r = form.querySelector('input[name=' + nome + ']:checked'); return r ? r : null; }

    function endereco(extra) {
        var alvo = valor('alvo');
        var u = new URL(alvo.dataset.url, window.location.href);
        u.searchParams.set('layout', valor('layout').value);
        if ('soFolha' in alvo.dataset) u.searchParams.set('so_folha', '1');
        else u.searchParams.set('folha', form.querySelector('input[name=folha]').checked ? '1' : '0');
        if (valor('publico').value === 'professor') u.searchParams.set('gabarito', '1');
        Object.keys(extra || {}).forEach(function (k) { u.searchParams.set(k, extra[k]); });
        return u.pathname + u.search;
    }

    var tempo;
    function atualizar() {
        raiz.querySelector('[data-imprimir]').href = endereco({ imprimir: '1' });
        raiz.querySelector('[data-abrir]').href = endereco();
        var alvo = valor('alvo'), layout = valor('layout').parentElement.querySelector('strong').textContent;
        raiz.querySelector('[data-previa-legenda]').textContent =
            (alvo.value === 'todas' ? 'Todas as versões' : alvo.parentElement.querySelector('strong').textContent) +
            (alvo.value === 'folhas' ? '' : ' · ' + layout) +
            (valor('publico').value === 'professor' ? ' · versão do professor' : '');
        clearTimeout(tempo);
        tempo = setTimeout(function () { previa.src = endereco({ embed: '1' }); }, 150);
        try { localStorage.setItem('dw-prova-layout', valor('layout').value); } catch (e) { /* ok */ }
    }

    function escalar() {
        var escala = Math.min(1, moldura.clientWidth / LARGURA);
        previa.style.width = LARGURA + 'px';
        previa.style.height = Math.round(moldura.clientHeight / escala) + 'px';
        previa.style.transform = 'scale(' + escala + ')';
    }

    // A Folha de Resposta é uma configuração da prova: salva ao marcar/desmarcar
    form.querySelector('input[name=folha]').addEventListener('change', function (e) {
        var dados = new FormData();
        dados.append('csrfmiddlewaretoken', token);
        if (e.target.checked) dados.append('folha', '1');
        var aviso = raiz.querySelector('[data-salvo]');
        fetch(raiz.dataset.urlFolha, { method: 'POST', credentials: 'same-origin', headers: { 'Accept': 'application/json', 'X-CSRFToken': token }, body: dados })
            .then(function (r) { return r.json(); })
            .then(function () { aviso.textContent = 'Preferência salva na prova ✓'; aviso.classList.remove('erro'); aviso.classList.add('ver'); })
            .catch(function () { aviso.textContent = 'Não foi possível salvar (vale só para esta impressão).'; aviso.classList.add('ver', 'erro'); });
    });

    function opcaoFolha() {
        var so = 'soFolha' in valor('alvo').dataset, caixa = form.querySelector('input[name=folha]');
        caixa.disabled = so;
        caixa.closest('label').classList.toggle('pv-desativado', so);
    }
    form.addEventListener('change', function () { opcaoFolha(); atualizar(); });
    opcaoFolha();
    window.addEventListener('resize', escalar);
    escalar();
    atualizar();
})();
