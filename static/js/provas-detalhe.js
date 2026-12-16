/* Detalhe da prova: arrastar e soltar para mudar a ordem das questões da versão aberta. */
(function () {
    'use strict';
    var lista = document.querySelector('[data-itens]');
    if (!lista) return;
    var status = document.querySelector('[data-salvo]');
    var token = lista.querySelector('input[name=csrfmiddlewaretoken]').value;
    var arrastado = null, ordemAntes = null;

    function itens() { return [].slice.call(lista.querySelectorAll('.pv-it')); }
    function ordem() { return itens().map(function (li) { return parseInt(li.dataset.id, 10); }); }
    function limparAlvos() { itens().forEach(function (li) { li.classList.remove('alvo-antes', 'alvo-depois'); }); }

    function renumerar() {
        var todos = itens();
        todos.forEach(function (li, i) {
            li.querySelector('[data-num]').textContent = i + 1;
            var sobe = li.querySelector('button[value=subir]'), desce = li.querySelector('button[value=descer]');
            if (sobe) sobe.disabled = i === 0;
            if (desce) desce.disabled = i === todos.length - 1;
        });
    }

    function avisar(texto, erro) {
        status.textContent = texto;
        status.classList.toggle('erro', !!erro);
        status.classList.add('ver');
        clearTimeout(avisar.t);
        avisar.t = setTimeout(function () { status.classList.remove('ver'); }, erro ? 6000 : 2200);
    }

    function salvar(anterior) {
        avisar('Salvando…');
        fetch(lista.dataset.url, {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
            body: JSON.stringify({ ordem: ordem() })
        }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok && d.ok, d: d }; }); })
          .then(function (res) {
              if (res.ok) { avisar('Ordem salva ✓'); return; }
              throw new Error(res.d && res.d.erro);
          })
          .catch(function (e) {
              // Volta à ordem anterior para a tela não mentir sobre o que está salvo
              anterior.forEach(function (id) { lista.appendChild(lista.querySelector('[data-id="' + id + '"]')); });
              renumerar();
              avisar((e && e.message) || 'Não foi possível salvar a ordem. Tente de novo.', true);
          });
    }

    lista.addEventListener('dragstart', function (e) {
        var li = e.target.closest && e.target.closest('.pv-it');
        if (!li || e.target.closest('button, a, form')) return;
        arrastado = li; ordemAntes = ordem();
        li.classList.add('arrastando');
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', li.dataset.id);
    });
    lista.addEventListener('dragover', function (e) {
        if (!arrastado) return;
        var li = e.target.closest('.pv-it');
        if (!li || li === arrastado) return;
        e.preventDefault();
        var r = li.getBoundingClientRect(), antes = e.clientY < r.top + r.height / 2;
        limparAlvos();
        li.classList.add(antes ? 'alvo-antes' : 'alvo-depois');
    });
    lista.addEventListener('drop', function (e) {
        if (!arrastado) return;
        e.preventDefault();
        var li = e.target.closest('.pv-it');
        if (li && li !== arrastado) {
            var r = li.getBoundingClientRect();
            lista.insertBefore(arrastado, e.clientY < r.top + r.height / 2 ? li : li.nextSibling);
        }
    });
    lista.addEventListener('dragend', function () {
        if (!arrastado) return;
        arrastado.classList.remove('arrastando');
        limparAlvos();
        var mudou = ordem().join() !== ordemAntes.join();
        var anterior = ordemAntes;
        arrastado = null; ordemAntes = null;
        if (mudou) { renumerar(); salvar(anterior); }
    });
})();

/* Linhas para resposta de cada questão: salva sozinho ao alterar (vale para todas as versões). */
(function () {
    'use strict';
    document.querySelectorAll('[data-linhas-form]').forEach(function (form) {
        var campo = form.querySelector('[data-linhas-input]');
        var token = form.querySelector('input[name=csrfmiddlewaretoken]').value;
        form.addEventListener('submit', function (e) { e.preventDefault(); salvar(); });
        campo.addEventListener('change', salvar);
        function salvar() {
            var n = Math.max(0, Math.min(60, parseInt(campo.value, 10) || 0));
            campo.value = n;
            campo.classList.remove('salvo', 'erro');
            fetch(form.action, {
                method: 'POST', credentials: 'same-origin',
                headers: { 'X-CSRFToken': token, 'Accept': 'application/json' },
                body: new FormData(form)
            }).then(function (r) { return r.json(); })
              .then(function (d) { campo.classList.add(d.ok ? 'salvo' : 'erro'); campo.title = d.ok ? 'Salvo' : 'Não foi possível salvar'; })
              .catch(function () { campo.classList.add('erro'); campo.title = 'Não foi possível salvar'; });
        }
    });
})();
