/* Nova prova: filtros da lista de questões (sem recarregar) e resumo da configuração ao vivo. */
(function () {
    'use strict';
    var form = document.getElementById('form-prova');
    if (!form) return;
    var $ = function (s) { return form.querySelector(s); };
    var $$ = function (s) { return [].slice.call(form.querySelectorAll(s)); };
    var itens = $$('[data-q]');
    var fCap = $('#f-capitulo'), fTipo = $('#f-tipo'), fBusca = $('#f-busca');

    function disciplinasMarcadas() {
        return $$('[data-disciplina-chip]').filter(function (c) { return c.checked; }).map(function (c) { return c.value; });
    }

    function filtrar() {
        var ds = disciplinasMarcadas(), cap = fCap.value, tipo = fTipo.value;
        var termo = (fBusca.value || '').trim().toLowerCase();
        // Capítulos: só os das disciplinas marcadas
        [].forEach.call(fCap.options, function (o) {
            if (!o.dataset.disciplina) return;
            o.hidden = ds.indexOf(o.dataset.disciplina) < 0;
        });
        if (fCap.selectedOptions[0] && fCap.selectedOptions[0].hidden) { fCap.value = ''; cap = ''; }
        var visiveis = 0;
        itens.forEach(function (el) {
            var caixa = el.querySelector('input');
            var naDisciplina = ds.indexOf(el.dataset.disciplina) >= 0;
            if (!naDisciplina) caixa.checked = false;   // disciplina desmarcada: a questão sai do banco
            var ok = naDisciplina && (!cap || el.dataset.aula === cap) && (!tipo || el.dataset.tipo === tipo)
                && (!termo || el.dataset.busca.indexOf(termo) >= 0);
            el.hidden = !ok;
            if (ok) visiveis++;
        });
        $('[data-cont-visiveis]').textContent = visiveis;
        var nenhuma = $('[data-nenhuma]');
        if (nenhuma) {
            nenhuma.classList.toggle('pv-esconder', visiveis > 0 || !itens.length);
            nenhuma.textContent = ds.length ? 'Nenhuma questão com esses filtros.' : 'Marque ao menos uma disciplina acima para ver as questões.';
        }
        resumo();
    }

    function n(id) { var v = parseInt($('#' + id).value, 10); return isNaN(v) ? 0 : v; }
    function radio(nome) { var r = $('input[name=' + nome + ']:checked'); return r ? r.value : ''; }

    function resumo() {
        var selecionadas = itens.filter(function (el) { return el.querySelector('input').checked; }).length;
        $('[data-cont-selecionadas]').textContent = selecionadas;
        var modo = radio('modo_variacao'), qtd = radio('modo_quantidade');
        var total = n('total'), versoes = n('versoes'), dif = n('diferentes');
        var multiplas = modo === 'questoes' && versoes > 1;
        $('[data-bloco-quantidade]').classList.toggle('pv-esconder', !multiplas);
        $('[data-bloco-diferentes]').classList.toggle('pv-esconder', !(multiplas && qtd === 'base'));
        $('#diferentes').max = Math.max(1, total);

        var k = !multiplas ? 0 : (qtd === 'exata' ? total : dif);
        var necessarias = (total - k) + k * Math.max(1, versoes);
        var erro = '', texto = '';
        if (total < 1) erro = 'Informe ao menos 1 questão por versão.';
        else if (versoes < 1 || versoes > 26) erro = 'Use de 1 a 26 versões.';
        else if (multiplas && qtd === 'base' && (dif < 1 || dif > total)) erro = 'As questões diferentes devem ficar entre 1 e ' + total + '.';
        else if (modo === 'ordem' && versoes > 1 && !$('input[name=embaralhar_questoes]').checked && !$('input[name=embaralhar_alternativas]').checked)
            erro = 'Marque ao menos um embaralhamento, senão as versões sairiam iguais.';
        else if (!disciplinasMarcadas().length) erro = 'Escolha ao menos uma disciplina.';
        else if (['instituicao', 'curso', 'disciplina_cabecalho', 'professor_nome', 'titulo'].some(function (id) { return !$('#' + id).value.trim(); }))
            erro = 'Preencha o cabeçalho completo e o título da prova (passo 1).';
        else if (selecionadas < necessarias) erro = 'Faltam ' + (necessarias - selecionadas) + ' questão(ões): selecione mais ou reduza a configuração.';

        if (!erro) {
            var v = versoes > 1 ? versoes + ' versões' : '1 versão';
            if (modo === 'ordem' || versoes < 2) texto = v + ' com as mesmas ' + total + ' questões' + (versoes > 1 ? ', em ordens diferentes.' : '.');
            else if (qtd === 'exata') texto = v + ' de ' + total + ' questões, sem nenhuma repetida entre elas.';
            else texto = v + ': ' + (total - k) + ' questões comuns a todas + ' + k + ' exclusivas de cada versão.';
            if (selecionadas > necessarias) texto += ' As demais questões do banco ficam disponíveis para trocas.';
        }
        $('[data-r-necessarias]').textContent = necessarias > 0 ? necessarias : 0;
        $('[data-r-selecionadas]').textContent = selecionadas;
        $('[data-r-texto]').textContent = erro || texto;
        var caixa = $('[data-resumo]');
        caixa.classList.toggle('ok', !erro);
        caixa.classList.toggle('erro', !!erro);
        $('[data-enviar]').disabled = !!erro;
    }

    // Disciplina do cabeçalho: acompanha as disciplinas marcadas até o professor editar o campo
    var cabDisc = $('[data-disciplina-cab]'), cabAuto = cabDisc && !cabDisc.value.trim();
    if (cabDisc) cabDisc.addEventListener('input', function () { cabAuto = !cabDisc.value.trim(); });
    function preencherCabecalho() {
        if (!cabDisc || !cabAuto) return;
        cabDisc.value = $$('[data-disciplina-chip]').filter(function (c) { return c.checked; })
            .map(function (c) { return c.dataset.nome; }).join(' / ');
    }
    $$('[data-disciplina-chip]').forEach(function (c) { c.addEventListener('change', function () { preencherCabecalho(); filtrar(); }); });
    preencherCabecalho();
    [fCap, fTipo].forEach(function (s) { s.addEventListener('change', filtrar); });
    fBusca.addEventListener('input', filtrar);
    $$('[data-marcar]').forEach(function (b) {
        b.addEventListener('click', function () {
            var marcar = b.dataset.marcar === '1';
            itens.forEach(function (el) { if (!el.hidden) el.querySelector('input').checked = marcar; });
            resumo();
        });
    });
    form.addEventListener('change', function (e) { if (e.target.closest('[data-q]') || e.target.closest('.pv-lateral')) resumo(); });
    form.addEventListener('input', function (e) { if (e.target !== fBusca) resumo(); });
    filtrar();
})();
