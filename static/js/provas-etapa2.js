/* Etapa 2: adicionar questões do banco à prova, ordenar (arrastar/setas), escolher as linhas de resposta.
   A ordem dos <input name="questoes"> no formulário é a ordem enviada ao servidor. */
(function () {
    'use strict';
    var form = document.getElementById('form-etapa2');
    if (!form) return;
    var $ = function (s, el) { return (el || form).querySelector(s); };
    var $$ = function (s, el) { return [].slice.call((el || form).querySelectorAll(s)); };
    var plano = JSON.parse(form.dataset.plano);
    var linhasIniciais = JSON.parse(form.dataset.linhas || '{}');
    var lista = $('[data-selecionadas]');
    var tpl = document.getElementById('tpl-selecionada');
    var cards = {};
    $$('[data-q]').forEach(function (c) { cards[c.dataset.q] = c; });

    function grupo(i) {
        var b = plano.base, k = plano.diferentes, v = plano.versoes;
        if (!k) return i < b ? ['Na prova', 'base'] : ['Reserva', 'reserva'];
        if (i < b) return ['Base comum', 'base'];
        var j = i - b;
        if (j < k * v) { var n = Math.floor(j / k) + 1; return ['Só na ' + plano.codigo + '-' + (n < 10 ? '0' : '') + n, 'exclusiva']; }
        return ['Reserva', 'reserva'];
    }

    function atualizar() {
        var itens = $$('.pv-sel', lista);
        itens.forEach(function (li, i) {
            $('[data-num]', li).textContent = i + 1;
            var g = grupo(i), selo = $('[data-grupo]', li);
            selo.textContent = g[0];
            selo.className = 'pv-selo pv-grupo ' + g[1];
            $('[data-subir]', li).disabled = i === 0;
            $('[data-descer]', li).disabled = i === itens.length - 1;
        });
        Object.keys(cards).forEach(function (id) {
            var dentro = !!$('.pv-sel[data-id="' + id + '"]', lista);
            cards[id].classList.toggle('na-prova', dentro);
            var b = $('[data-adicionar]', cards[id]);
            b.querySelector('span').textContent = dentro ? 'Na prova — remover' : 'Adicionar';
            b.querySelector('i').className = dentro ? 'fas fa-check' : 'fas fa-plus';
            b.setAttribute('aria-pressed', dentro ? 'true' : 'false');
        });
        var total = itens.length, falta = plano.necessarias - total;
        $('[data-r-selecionadas]').textContent = total;
        $('[data-sel-vazio]').classList.toggle('pv-esconder', total > 0);
        var texto = falta > 0 ? 'Faltam ' + falta + ' questão(ões) para gerar a prova.'
            : 'Pronto para gerar.' + (total > plano.necessarias ? ' ' + (total - plano.necessarias) + ' ficam de reserva para trocas.' : '');
        $('[data-r-texto]').textContent = texto;
        $('[data-resumo]').classList.toggle('ok', falta <= 0);
        $('[data-resumo]').classList.toggle('erro', falta > 0);
        $('[data-enviar]').disabled = falta > 0;
        filtrar();
    }

    function adicionar(id, linhas) {
        var c = cards[id];
        if (!c || $('.pv-sel[data-id="' + id + '"]', lista)) return;
        var li = tpl.content.firstElementChild.cloneNode(true);
        li.dataset.id = id;
        $('input[name=questoes]', li).value = id;
        $('[data-codigo]', li).textContent = c.dataset.codigo;
        $('[data-tipo]', li).textContent = c.dataset.tipoNome;
        $('[data-resumo-q]', li).textContent = c.dataset.resumo;
        var campo = $('[data-linhas]', li);
        campo.name = 'linhas_' + id;
        campo.value = linhas != null ? linhas : c.dataset.linhas;
        campo.setAttribute('aria-label', 'Linhas de resposta da questão ' + c.dataset.codigo);
        if (c.dataset.tipo === 'DISSERTATIVA') li.classList.add('dissertativa');
        lista.appendChild(li);
    }

    function remover(id) { var li = $('.pv-sel[data-id="' + id + '"]', lista); if (li) li.remove(); }

    // Banco: adicionar/remover
    $$('[data-adicionar]').forEach(function (b) {
        b.addEventListener('click', function () {
            var id = b.closest('[data-q]').dataset.q;
            if ($('.pv-sel[data-id="' + id + '"]', lista)) remover(id); else adicionar(id);
            atualizar();
        });
    });

    // Lista da prova: setas, remover, linhas
    lista.addEventListener('click', function (e) {
        var li = e.target.closest('.pv-sel');
        if (!li) return;
        if (e.target.closest('[data-subir]') && li.previousElementSibling) lista.insertBefore(li, li.previousElementSibling);
        else if (e.target.closest('[data-descer]') && li.nextElementSibling) lista.insertBefore(li.nextElementSibling, li);
        else if (e.target.closest('[data-remover]')) li.remove();
        else if (e.target.closest('[data-menos], [data-mais]')) {
            var campo = $('[data-linhas]', li), v = parseInt(campo.value, 10) || 0;
            campo.value = Math.max(0, Math.min(60, v + (e.target.closest('[data-mais]') ? 1 : -1)));
            return;
        } else return;
        atualizar();
    });
    lista.addEventListener('change', function (e) {
        if (e.target.matches('[data-linhas]')) e.target.value = Math.max(0, Math.min(60, parseInt(e.target.value, 10) || 0));
    });

    // Arrastar e soltar
    var arrastado = null;
    lista.addEventListener('dragstart', function (e) {
        var li = e.target.closest && e.target.closest('.pv-sel');
        if (!li || e.target.closest('input, button')) { if (li) e.preventDefault(); return; }
        arrastado = li; li.classList.add('arrastando');
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', li.dataset.id);
    });
    lista.addEventListener('dragover', function (e) {
        if (!arrastado) return;
        var li = e.target.closest('.pv-sel');
        if (!li || li === arrastado) return;
        e.preventDefault();
        var r = li.getBoundingClientRect();
        lista.insertBefore(arrastado, e.clientY < r.top + r.height / 2 ? li : li.nextSibling);
    });
    lista.addEventListener('drop', function (e) { if (arrastado) e.preventDefault(); });
    lista.addEventListener('dragend', function () {
        if (!arrastado) return;
        arrastado.classList.remove('arrastando'); arrastado = null; atualizar();
    });

    // Filtros do banco
    var fDisc = document.getElementById('f-disciplina'), fCap = document.getElementById('f-capitulo'),
        fTipo = document.getElementById('f-tipo'), fBusca = document.getElementById('f-busca'), fOcultar = document.getElementById('f-ocultar');
    function filtrar() {
        var d = fDisc.value, cap = fCap.value, tipo = fTipo.value, termo = (fBusca.value || '').trim().toLowerCase();
        [].forEach.call(fCap.options, function (o) { if (o.dataset.disciplina) o.hidden = !!d && o.dataset.disciplina !== d; });
        if (fCap.selectedOptions[0] && fCap.selectedOptions[0].hidden) { fCap.value = ''; cap = ''; }
        var visiveis = 0;
        Object.keys(cards).forEach(function (id) {
            var c = cards[id];
            var ok = (!d || c.dataset.disciplina === d) && (!cap || c.dataset.aula === cap) && (!tipo || c.dataset.tipo === tipo)
                && (!termo || c.dataset.busca.indexOf(termo) >= 0) && !(fOcultar.checked && c.classList.contains('na-prova'));
            c.hidden = !ok;
            if (ok) visiveis++;
        });
        $('[data-cont-visiveis]').textContent = visiveis;
        var nenhuma = $('[data-nenhuma]');
        if (nenhuma) nenhuma.classList.toggle('pv-esconder', visiveis > 0 || !Object.keys(cards).length);
    }
    [fDisc, fCap, fTipo, fOcultar].forEach(function (s) { s.addEventListener('change', filtrar); });
    fBusca.addEventListener('input', filtrar);

    // Estado inicial: a seleção salva (ou a que voltou com erro), na ordem gravada
    JSON.parse(form.dataset.ordem || '[]').forEach(function (id) { adicionar(String(id), linhasIniciais[id]); });
    atualizar();
})();
