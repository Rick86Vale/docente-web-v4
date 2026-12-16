/* Etapa 1: cabeçalho, disciplinas, tipo e versões. Mostra ao vivo quantas questões a configuração
   precisa e quantas existem nas disciplinas marcadas para o tipo de prova escolhido. */
(function () {
    'use strict';
    var form = document.getElementById('form-etapa1');
    if (!form) return;
    var $ = function (s) { return form.querySelector(s); };
    var $$ = function (s) { return [].slice.call(form.querySelectorAll(s)); };
    var contagem = JSON.parse(form.dataset.contagem || '{}');
    var tiposPorProva = JSON.parse(form.dataset.tipos || '{}');

    function radio(nome) { var r = $('input[name=' + nome + ']:checked'); return r ? r.value : ''; }
    function n(id) { var v = parseInt($('#' + id).value, 10); return isNaN(v) ? 0 : v; }
    function marcadas() { return $$('[data-disciplina-chip]').filter(function (c) { return c.checked; }); }

    function disponiveisDa(disciplinaId) {
        var porTipo = contagem[disciplinaId] || {}, tipos = tiposPorProva[radio('tipo_prova')] || [];
        return tipos.reduce(function (soma, t) { return soma + (porTipo[t] || 0); }, 0);
    }

    // Disciplina do cabeçalho acompanha as disciplinas marcadas até o professor editar o campo
    var cab = $('[data-disciplina-cab]'), cabAuto = cab && !cab.value.trim();
    if (cab) cab.addEventListener('input', function () { cabAuto = !cab.value.trim(); });
    function preencherCabecalho() {
        if (cab && cabAuto) cab.value = marcadas().map(function (c) { return c.dataset.nome; }).join(' / ');
    }

    function atualizar() {
        $$('[data-n-disciplina]').forEach(function (s) {
            var q = disponiveisDa(s.dataset.nDisciplina);
            s.textContent = q;
            s.classList.toggle('zero', q === 0);
        });
        var disponiveis = marcadas().reduce(function (soma, c) { return soma + disponiveisDa(c.value); }, 0);
        var modo = radio('modo_variacao'), qtd = radio('modo_quantidade');
        var total = n('total'), versoes = n('versoes'), dif = n('diferentes');
        var multiplas = modo === 'questoes' && versoes > 1;
        $('[data-bloco-quantidade]').classList.toggle('pv-esconder', !multiplas);
        $('[data-bloco-diferentes]').classList.toggle('pv-esconder', !(multiplas && qtd === 'base'));
        $('#diferentes').max = Math.max(1, total);
        var k = !multiplas ? 0 : (qtd === 'exata' ? total : dif);
        var necessarias = Math.max(0, (total - k) + k * Math.max(1, versoes));

        var erro = '', texto = '';
        if (['instituicao', 'curso', 'disciplina_cabecalho', 'professor_nome', 'titulo'].some(function (id) { return !$('#' + id).value.trim(); }))
            erro = 'Preencha o cabeçalho e o título da prova.';
        else if (!marcadas().length) erro = 'Escolha ao menos uma disciplina.';
        else if (total < 1) erro = 'Informe ao menos 1 questão por versão.';
        else if (versoes < 1 || versoes > 26) erro = 'Use de 1 a 26 versões.';
        else if (multiplas && qtd === 'base' && (dif < 1 || dif > total)) erro = 'As questões diferentes devem ficar entre 1 e ' + total + '.';
        else if (modo === 'ordem' && versoes > 1 && !$('input[name=embaralhar_questoes]').checked && !$('input[name=embaralhar_alternativas]').checked)
            erro = 'Marque ao menos um embaralhamento, senão as versões sairiam iguais.';
        else if (disponiveis < necessarias)
            erro = 'Você tem ' + disponiveis + ' questões desse tipo nessas disciplinas; a configuração precisa de ' + necessarias + '.';
        if (!erro) {
            var v = versoes > 1 ? versoes + ' versões' : '1 versão';
            if (modo === 'ordem' || versoes < 2) texto = v + ' com as mesmas ' + total + ' questões' + (versoes > 1 ? ', em ordens diferentes.' : '.');
            else if (qtd === 'exata') texto = v + ' de ' + total + ' questões, sem nenhuma repetida entre elas.';
            else texto = v + ': ' + (total - k) + ' comuns a todas + ' + k + ' exclusivas de cada versão.';
            texto += ' Na próxima etapa você escolhe e ordena as ' + necessarias + ' questões.';
        }
        $('[data-r-necessarias]').textContent = necessarias;
        $('[data-r-disponiveis]').textContent = disponiveis;
        $('[data-r-texto]').textContent = erro || texto;
        var caixa = $('[data-resumo]');
        caixa.classList.toggle('ok', !erro);
        caixa.classList.toggle('erro', !!erro);
        $('[data-enviar]').disabled = !!erro;
    }

    $$('[data-disciplina-chip]').forEach(function (c) { c.addEventListener('change', preencherCabecalho); });
    form.addEventListener('change', atualizar);
    form.addEventListener('input', atualizar);
    preencherCabecalho();
    atualizar();
})();
