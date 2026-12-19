/* static/js/planos.js — Planos de Aula: seletor da BNCC, etapas/recursos do editor (adicionar, reordenar,
   remover, soma dos minutos), concluir aula/etapa sem recarregar, arrastar aulas no calendário e copiar textos. */
(function () {
    'use strict';

    function csrf() {
        var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
        var campo = document.querySelector('input[name=csrfmiddlewaretoken]');
        return campo ? campo.value : (m ? decodeURIComponent(m[1]) : '');
    }

    function post(url, dados) {
        var corpo = new FormData();
        Object.keys(dados || {}).forEach(function (k) { corpo.append(k, dados[k]); });
        return fetch(url, { method: 'POST', body: corpo, credentials: 'same-origin',
                            headers: { 'X-CSRFToken': csrf(), 'Accept': 'application/json' } })
            .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.erro || 'Erro'); return j; }); });
    }

    /* ---------- BNCC: busca por código ou palavra e chips das escolhidas ---------- */
    document.querySelectorAll('[data-bncc]').forEach(function (caixa) {
        var entrada = caixa.querySelector('[data-bncc-busca]');
        var lista = caixa.querySelector('[data-bncc-resultados]');
        var escolhidas = caixa.querySelector('[data-bncc-escolhidas]');
        var url = caixa.dataset.bncc;
        var nome = caixa.dataset.campo || 'habilidades';
        var espera;

        function jaTem(id) { return !!escolhidas.querySelector('input[value="' + id + '"]'); }
        function adicionar(item) {
            if (jaTem(item.id)) return;
            var chip = document.createElement('span');
            chip.className = 'pl-bncc-chip';
            chip.title = item.descricao;
            chip.innerHTML = '<span></span><button type="button" aria-label="Remover">×</button>';
            chip.querySelector('span').textContent = item.codigo + ' – ' + item.descricao;
            var oculto = document.createElement('input');
            oculto.type = 'hidden'; oculto.name = nome; oculto.value = item.id;
            chip.appendChild(oculto);
            escolhidas.appendChild(chip);
        }
        escolhidas.addEventListener('click', function (ev) {
            if (ev.target.closest('button')) ev.target.closest('.pl-bncc-chip').remove();
        });
        function buscar() {
            fetch(url + '?q=' + encodeURIComponent(entrada.value.trim()), { credentials: 'same-origin' })
                .then(function (r) { return r.json(); })
                .then(function (j) {
                    lista.innerHTML = '';
                    if (!j.itens.length) {
                        lista.innerHTML = '<li class="pl-ajuda" style="padding:8px 10px;margin:0">Nada encontrado. Cadastre o código na aba BNCC.</li>';
                    }
                    j.itens.forEach(function (item) {
                        var li = document.createElement('li');
                        var b = document.createElement('button');
                        b.type = 'button';
                        b.innerHTML = '<b></b> <span></span>';
                        b.querySelector('b').textContent = item.codigo;
                        b.querySelector('span').textContent = '– ' + item.descricao.slice(0, 160) + (item.descricao.length > 160 ? '…' : '');
                        b.addEventListener('click', function () { adicionar(item); lista.hidden = true; entrada.value = ''; entrada.focus(); });
                        li.appendChild(b); lista.appendChild(li);
                    });
                    lista.hidden = false;
                });
        }
        entrada.addEventListener('input', function () { clearTimeout(espera); espera = setTimeout(buscar, 220); });
        entrada.addEventListener('focus', buscar);
        entrada.addEventListener('keydown', function (ev) {
            if (ev.key === 'Enter') { ev.preventDefault(); var b = lista.querySelector('button'); if (b) b.click(); }
            if (ev.key === 'Escape') lista.hidden = true;
        });
        document.addEventListener('click', function (ev) { if (!caixa.contains(ev.target)) lista.hidden = true; });
    });

    /* ---------- Editor: linhas dinâmicas (formsets) ---------- */
    document.querySelectorAll('[data-formset]').forEach(function (bloco) {
        var prefixo = bloco.dataset.formset;
        var lista = bloco.querySelector('[data-linhas]');
        var modelo = bloco.querySelector('template[data-modelo]');
        var total = bloco.querySelector('input[name="' + prefixo + '-TOTAL_FORMS"]');

        function renumerar() {
            lista.querySelectorAll('[data-linha]').forEach(function (linha, i) {
                var ordem = linha.querySelector('[data-ordem]');
                if (ordem) ordem.value = i + 1;
            });
            somar();
        }
        function somar() {
            var painel = document.querySelector('[data-tempo]');
            if (!painel || prefixo !== 'etapas') return;
            var soma = 0;
            lista.querySelectorAll('[data-linha]:not(.removida) [data-minutos]').forEach(function (c) { soma += parseInt(c.value, 10) || 0; });
            var dur = parseInt((document.getElementById('id_duracao_min') || {}).value, 10) || 0;
            var qtd = parseInt((document.getElementById('id_quantidade_aulas') || {}).value, 10) || 1;
            var alvo = dur * qtd;
            painel.querySelector('[data-soma]').textContent = soma;
            painel.querySelector('[data-alvo]').textContent = alvo;
            painel.querySelector('.barra span').style.width = Math.min(100, alvo ? soma * 100 / alvo : 0) + '%';
            painel.classList.toggle('excede', soma > alvo);
            painel.classList.toggle('ok', soma === alvo && alvo > 0);
            var falta = painel.querySelector('[data-falta]');
            falta.textContent = soma === alvo ? 'tempo fechado' : (soma > alvo ? (soma - alvo) + ' min a mais' : (alvo - soma) + ' min livres');
        }
        bloco.addEventListener('input', function (ev) { if (ev.target.matches('[data-minutos]')) somar(); });
        ['id_duracao_min', 'id_quantidade_aulas'].forEach(function (id) {
            var c = document.getElementById(id); if (c) c.addEventListener('input', somar);
        });

        bloco.querySelectorAll('[data-adicionar]').forEach(function (botao) {
            botao.addEventListener('click', function () {
                var n = parseInt(total.value, 10);
                var html = modelo.innerHTML.replace(/__prefix__/g, n);
                var tmp = document.createElement('div');
                tmp.innerHTML = html.trim();
                var linha = tmp.firstElementChild;
                if (botao.dataset.tipo) {
                    var tipo = linha.querySelector('select[name$="-tipo"]'); if (tipo) tipo.value = botao.dataset.tipo;
                    var titulo = linha.querySelector('input[name$="-titulo"]'); if (titulo && botao.dataset.titulo) titulo.value = botao.dataset.titulo;
                }
                lista.appendChild(linha);
                total.value = n + 1;
                renumerar();
                var foco = linha.querySelector('input[type=text], input:not([type=hidden])'); if (foco) foco.focus();
            });
        });
        lista.addEventListener('click', function (ev) {
            var b = ev.target.closest('button[data-acao]'); if (!b) return;
            var linha = b.closest('[data-linha]');
            if (b.dataset.acao === 'subir' && linha.previousElementSibling) lista.insertBefore(linha, linha.previousElementSibling);
            if (b.dataset.acao === 'descer' && linha.nextElementSibling) lista.insertBefore(linha.nextElementSibling, linha);
            if (b.dataset.acao === 'remover') {
                var del = linha.querySelector('input[name$="-DELETE"]');
                var nova = !linha.querySelector('input[name$="-id"]') || !linha.querySelector('input[name$="-id"]').value;
                if (nova) { linha.remove(); }
                else { del.checked = !del.checked; linha.classList.toggle('removida', del.checked);
                       b.setAttribute('aria-label', del.checked ? 'Desfazer remoção' : 'Remover'); }
            }
            renumerar();
        });
        if (window.Sortable) {
            Sortable.create(lista, { handle: '.alca', animation: 150, onEnd: renumerar });
        }
        renumerar();
    });

    /* ---------- Concluir aula / etapa sem recarregar ---------- */
    document.addEventListener('submit', function (ev) {
        var form = ev.target;
        if (!form.matches('[data-alternar]')) return;
        ev.preventDefault();
        var campo = form.querySelector('[data-valor]');
        var botao = form.querySelector('button');
        post(form.action, { concluida: campo.value, concluido: campo.value }).then(function (j) {
            var feito = j.concluida !== undefined ? j.concluida : j.concluido;
            campo.value = feito ? '0' : '1';
            botao.classList.toggle('feito', feito);
            botao.setAttribute('aria-pressed', feito ? 'true' : 'false');
            var alvo = form.closest('[data-item]');
            if (alvo) alvo.classList.toggle(alvo.dataset.item || 'feita', feito);
            var placar = document.querySelector('[data-placar]');
            if (placar && j.total !== undefined) placar.textContent = j.feitas + ' de ' + j.total;
        }).catch(function () { form.submit(); });
    });

    /* ---------- Calendário: arrastar a aula para outro dia ---------- */
    if (window.Sortable) {
        document.querySelectorAll('[data-dia]').forEach(function (zona) {
            Sortable.create(zona, {
                group: 'calendario', animation: 150, draggable: '[data-mover]', delay: 150, delayOnTouchOnly: true,
                onAdd: function (ev) {
                    var item = ev.item;
                    post(item.dataset.mover, { data: zona.dataset.dia }).catch(function (e) {
                        alert('Não foi possível reagendar: ' + e.message); location.reload();
                    });
                }
            });
        });
    }

    /* ---------- Copiar (prompt, link) ---------- */
    document.addEventListener('click', function (ev) {
        var b = ev.target.closest('[data-copiar]'); if (!b) return;
        var alvo = document.querySelector(b.dataset.copiar); if (!alvo) return;
        var texto = alvo.value !== undefined ? alvo.value : alvo.textContent;
        (navigator.clipboard ? navigator.clipboard.writeText(texto) : Promise.reject()).catch(function () {
            alvo.select && alvo.select(); document.execCommand('copy');
        }).finally(function () {
            var antes = b.innerHTML; b.classList.add('copiado'); b.innerHTML = '<i class="fas fa-check"></i> Copiado';
            setTimeout(function () { b.classList.remove('copiado'); b.innerHTML = antes; }, 1800);
        });
    });

    /* ---------- Prompt do plano (editor): busca e mostra ---------- */
    document.querySelectorAll('[data-carregar-prompt]').forEach(function (botao) {
        botao.addEventListener('click', function () {
            var area = document.querySelector(botao.dataset.alvo);
            fetch(botao.dataset.carregarPrompt, { credentials: 'same-origin' }).then(function (r) { return r.json(); })
                .then(function (j) { area.value = j.prompt; area.hidden = false; area.focus(); area.select(); });
        });
    });
})();
