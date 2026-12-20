/* static/js/provas-lote.js — Correção em lote das Folhas de Resposta (no computador).
 *
 * Para cada imagem (JPG/PNG) ou página de PDF (pdf.js):
 *   1) QR Code (BarcodeDetector do navegador ou jsQR) -> código da versão e orientação da folha;
 *   2) gira a página se ela estiver de cabeça para baixo/deitada;
 *   3) lê as bolinhas com o mesmo motor do leitor do celular (provas-omr.js, LeitorOMR.ler);
 *   4) aplica o gabarito da versão (mesma regra do servidor) e mostra a nota para conferência.
 * Ao salvar, o servidor recalcula a nota de cada folha com o gabarito do banco.
 */
(function () {
    'use strict';
    var raiz = document.getElementById('lote');
    if (!raiz) return;
    var $ = function (s) { return raiz.querySelector(s); };
    var LETRAS = 'ABCDE';
    var MAX_LADO = 2200;
    var versoes = JSON.parse(document.getElementById('lote-versoes').textContent);
    var codigosProva = versoes.map(function (v) { return v.codigo; });
    var limite = parseInt(raiz.dataset.limite, 10) || 300;
    var el = {
        arquivos: $('[data-arquivos]'), soltar: $('[data-soltar]'), notaMax: $('[data-nota-max]'),
        progresso: $('[data-progresso]'), barra: $('[data-barra]'), progressoTxt: $('[data-progresso-txt]'),
        revisao: $('[data-revisao]'), linhas: $('[data-linhas]'), contadores: $('[data-contadores]'),
        salvar: $('[data-salvar]'), limpar: $('[data-limpar]'), aviso: $('[data-aviso]'), resultado: $('[data-resultado]'),
        todas: $('[data-todas]'), zoom: $('[data-zoom]'), zoomImg: $('[data-zoom-img]')
    };
    var folhas = [], gabaritos = {}, ocupado = false, seq = 0, detector = null;
    if ('BarcodeDetector' in window) {
        try { detector = new window.BarcodeDetector({ formats: ['qr_code'] }); } catch (e) { detector = null; }
    }

    function csrf() { var c = raiz.querySelector('input[name=csrfmiddlewaretoken]'); return c ? c.value : ''; }
    function espera() { return new Promise(function (ok) { setTimeout(ok, 0); }); }
    function numero(v) { return Number(String(v).replace(',', '.')); }
    function fmt(v) { return (Math.round(v * 100) / 100).toLocaleString('pt-BR', { maximumFractionDigits: 2 }); }
    function notaMax() { var n = numero(el.notaMax.value); return n > 0 && n <= 1000 ? n : 10; }
    function extrairCodigo(texto) { var m = /P\d{4}[A-Z0-9]{4}-\d{2}/i.exec(texto || ''); return m ? m[0].toUpperCase() : null; }
    function esc(v) {
        return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function aviso(texto, tipo) { el.aviso.textContent = texto || ''; el.aviso.className = 'lt-aviso' + (tipo ? ' ' + tipo : ''); }

    /* ---------- gabaritos (mesmo endpoint do leitor do celular) ---------- */
    function gabarito(codigo) {
        if (!gabaritos[codigo]) {
            gabaritos[codigo] = fetch(raiz.dataset.urlBase + encodeURIComponent(codigo) + '/gabarito/', {
                credentials: 'same-origin', headers: { 'Accept': 'application/json' }
            }).then(function (r) { if (!r.ok) throw new Error('gabarito'); return r.json(); });
        }
        return gabaritos[codigo];
    }

    /* ---------- arquivos -> páginas (canvas) ---------- */
    function canvasDe(fonte, w, h) {
        var esc = Math.min(1, MAX_LADO / Math.max(w, h));
        if (Math.max(w, h) < 1200) esc = 1200 / Math.max(w, h);   // foto pequena: amplia um pouco para a leitura
        var c = document.createElement('canvas');
        c.width = Math.round(w * esc); c.height = Math.round(h * esc);
        var ctx = c.getContext('2d', { willReadFrequently: true });
        ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
        ctx.drawImage(fonte, 0, 0, c.width, c.height);
        return c;
    }

    function paginasDoArquivo(arquivo) {
        var pdf = arquivo.type === 'application/pdf' || /\.pdf$/i.test(arquivo.name);
        if (!pdf) {
            var abrir = window.createImageBitmap
                ? createImageBitmap(arquivo, { imageOrientation: 'from-image' }).catch(function () { return createImageBitmap(arquivo); })
                : new Promise(function (ok, erro) {
                    var img = new Image(); img.onload = function () { ok(img); }; img.onerror = erro; img.src = URL.createObjectURL(arquivo);
                });
            return abrir.then(function (img) {
                return [{ origem: arquivo.name, render: function () { return Promise.resolve(canvasDe(img, img.width, img.height)); } }];
            });
        }
        if (!window.pdfjsLib) return Promise.reject(new Error('O leitor de PDF não carregou. Verifique a internet e recarregue a página.'));
        pdfjsLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
        return arquivo.arrayBuffer().then(function (buf) { return pdfjsLib.getDocument({ data: buf }).promise; }).then(function (doc) {
            var paginas = [];
            for (var i = 1; i <= doc.numPages; i++) {
                (function (n) {
                    paginas.push({
                        origem: arquivo.name + ' · pág. ' + n,
                        render: function () {
                            return doc.getPage(n).then(function (pg) {
                                var v1 = pg.getViewport({ scale: 1 }), esc = MAX_LADO / Math.max(v1.width, v1.height);
                                var vp = pg.getViewport({ scale: esc }), c = document.createElement('canvas');
                                c.width = Math.round(vp.width); c.height = Math.round(vp.height);
                                var ctx = c.getContext('2d', { willReadFrequently: true });
                                ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
                                return pg.render({ canvasContext: ctx, viewport: vp }).promise.then(function () { pg.cleanup(); return c; });
                            });
                        }
                    });
                })(i);
            }
            return paginas;
        });
    }

    /* ---------- QR Code: código e orientação (ângulo da borda de cima do QR) ---------- */
    function lerQr(canvas) {
        function deCantos(texto, tl, tr) {
            var ang = Math.atan2(tr.y - tl.y, tr.x - tl.x);
            var quartos = ((Math.round(ang / (Math.PI / 2)) % 4) + 4) % 4;   // 0 reto, 1 = 90°, 2 = 180°, 3 = 270°
            return { codigo: extrairCodigo(texto), quartos: quartos, texto: texto };
        }
        var viaJsQr = function () {
            if (!window.jsQR) return null;
            // jsQR é mais rápido e confiável numa versão menor da página
            var esc = Math.min(1, 1400 / Math.max(canvas.width, canvas.height));
            var c = document.createElement('canvas'); c.width = Math.round(canvas.width * esc); c.height = Math.round(canvas.height * esc);
            var ctx = c.getContext('2d', { willReadFrequently: true }); ctx.drawImage(canvas, 0, 0, c.width, c.height);
            var d = ctx.getImageData(0, 0, c.width, c.height);
            var q = jsQR(d.data, d.width, d.height, { inversionAttempts: 'dontInvert' });
            return q ? deCantos(q.data, q.location.topLeftCorner, q.location.topRightCorner) : null;
        };
        if (detector) {
            return detector.detect(canvas).then(function (achados) {
                var a = (achados || []).find(function (x) { return extrairCodigo(x.rawValue); }) || (achados || [])[0];
                if (a && a.cornerPoints && a.cornerPoints.length >= 2) return deCantos(a.rawValue, a.cornerPoints[0], a.cornerPoints[1]);
                return viaJsQr();
            }).catch(viaJsQr);
        }
        return Promise.resolve(viaJsQr());
    }

    function girar(canvas, quartos) {
        if (!quartos) return canvas;
        var c = document.createElement('canvas'), lado = quartos % 2 === 1;
        c.width = lado ? canvas.height : canvas.width; c.height = lado ? canvas.width : canvas.height;
        var ctx = c.getContext('2d', { willReadFrequently: true });
        ctx.translate(c.width / 2, c.height / 2);
        ctx.rotate(-quartos * Math.PI / 2);
        ctx.drawImage(canvas, -canvas.width / 2, -canvas.height / 2);
        return c;
    }

    function lerBolinhas(canvas) {
        var ctx = canvas.getContext('2d', { willReadFrequently: true });
        return LeitorOMR.ler(ctx.getImageData(0, 0, canvas.width, canvas.height), { total: 100 });
    }

    function miniatura(canvas, leitura, cores) {
        var esc = Math.min(1, 1000 / canvas.width), c = document.createElement('canvas');
        var ctx = c.getContext('2d');
        // desenha a leitura na resolução original e depois reduz
        var tmp = document.createElement('canvas'); tmp.width = canvas.width; tmp.height = canvas.height;
        var tctx = tmp.getContext('2d'); tctx.drawImage(canvas, 0, 0);
        if (leitura && leitura.ok) LeitorOMR.desenhar(tctx, leitura, cores);
        c.width = Math.round(canvas.width * esc); c.height = Math.round(canvas.height * esc);
        ctx.drawImage(tmp, 0, 0, c.width, c.height);
        return c.toDataURL('image/jpeg', 0.72);
    }

    /* ---------- processamento ---------- */
    function processarPagina(pagina) {
        return pagina.render().then(function (canvas) {
            return lerQr(canvas).then(function (qr) {
                var folha = { id: ++seq, origem: pagina.origem, incluir: true, aluno: '', matricula: '', ajustes: 0 };
                if (qr && qr.quartos) canvas = girar(canvas, qr.quartos);
                var leitura = lerBolinhas(canvas);
                if (!leitura.ok && !qr) {   // sem QR: talvez esteja de cabeça para baixo
                    var invertida = girar(canvas, 2), l2 = lerBolinhas(invertida);
                    if (l2.ok) { canvas = invertida; leitura = l2; }
                }
                folha.leitura = leitura.ok ? leitura : null;
                folha.qr = qr ? qr.codigo : null;
                folha.canvas = canvas;   // liberado depois de gerar a miniatura
                if (!leitura.ok) {
                    folha.estado = 'erro';
                    folha.erro = qr ? 'Achei o QR Code, mas não os 4 quadrados pretos da grade (folha cortada, dobrada ou com sombra).'
                        : 'Não é uma Folha de Resposta ou a imagem está muito escura/borrada.';
                    folha.incluir = false;
                } else if (qr && qr.codigo && codigosProva.indexOf(qr.codigo) < 0) {
                    folha.estado = 'outra';
                    folha.erro = 'Folha da versão ' + qr.codigo + ', que não é desta prova.';
                    folha.incluir = false;
                } else {
                    folha.codigo = qr && qr.codigo ? qr.codigo : (codigosProva.length === 1 ? codigosProva[0] : null);
                    if (!folha.codigo) { folha.estado = 'escolher'; folha.incluir = false; }
                }
                return folha;
            });
        });
    }

    function aplicarGabarito(folha) {
        if (!folha.codigo || !folha.leitura) return Promise.resolve(folha);
        return gabarito(folha.codigo).then(function (g) {
            folha.gabarito = g;
            folha.lidas = folha.leitura.questoes.slice(0, g.total).map(function (q) { return q.letras; });
            if (!folha.marcacoes || folha.marcacoes.length !== g.total) {
                folha.marcacoes = folha.lidas.slice();
                folha.ajustes = 0;
            }
            folha.duvidas = folha.leitura.questoes.slice(0, g.total).map(function (q, i) {
                var alt = g.questoes[i] ? g.questoes[i].alternativas : 5;
                return q.duvida || q.marcadas.some(function (k) { return alt && k >= alt; });
            });
            if (folha.estado !== 'salva') folha.estado = 'ok';
            folha.thumb = null;
            return folha;
        }).catch(function () {
            folha.estado = 'erro'; folha.erro = 'Não consegui carregar o gabarito de ' + folha.codigo + '.'; folha.incluir = false;
            return folha;
        });
    }

    function calcular(folha) {
        var g = folha.gabarito;
        var r = { acertos: 0, erros: 0, brancos: 0, anuladas: 0, nota: 0, duvidas: 0, itens: [] };
        if (!g) return r;
        var validas = g.questoes.filter(function (q) { return q.tipo !== 'D' && q.correta !== null; });
        var valor = validas.length ? notaMax() / validas.length : 0;
        g.questoes.forEach(function (q, i) {
            var m = folha.marcacoes[i] || '', s;
            if (q.tipo === 'D' || q.correta === null) s = 'discursiva';
            else if (!m) s = 'branco';
            else if (m.length > 1) s = 'anulada';
            else s = m === q.letra ? 'acerto' : 'erro';
            if (r[s + 's'] !== undefined) r[s + 's']++;
            var duvida = folha.duvidas[i] && m === folha.lidas[i];
            if (duvida && s !== 'discursiva') r.duvidas++;
            r.itens.push({ n: q.n, marcado: m, situacao: s, gabarito: q.letra, duvida: duvida });
        });
        r.nota = Math.round(valor * r.acertos * 100) / 100;
        return r;
    }

    /* ---------- tabela de conferência ---------- */
    function opcoesVersao(folha) {
        var html = '<option value="">Escolha…</option>';
        versoes.forEach(function (v) {
            html += '<option value="' + v.codigo + '"' + (v.codigo === folha.codigo ? ' selected' : '') + '>' + v.codigo + '</option>';
        });
        return html;
    }

    function selo(folha, r) {
        if (folha.estado === 'salva') return '<span class="pv-selo verde"><i class="fas fa-check"></i> salva</span>';
        if (folha.estado === 'erro') return '<span class="pv-selo vermelho"><i class="fas fa-triangle-exclamation"></i> não lida</span>';
        if (folha.estado === 'outra') return '<span class="pv-selo vermelho">outra prova</span>';
        if (folha.estado === 'escolher') return '<span class="pv-selo ambar">escolha a versão</span>';
        if (r && r.duvidas) return '<span class="pv-selo ambar">' + r.duvidas + ' dúvida' + (r.duvidas > 1 ? 's' : '') + '</span>';
        if (!folha.qr) return '<span class="pv-selo cinza" title="Sem QR Code: versão escolhida pela prova de versão única">sem QR</span>';
        return '<span class="pv-selo verde">lida</span>';
    }

    function linha(folha) {
        var tr = document.createElement('tr');
        tr.dataset.id = folha.id;
        var r = folha.gabarito ? calcular(folha) : null;
        var bloqueada = folha.estado === 'salva';
        tr.className = 'lt-linha ' + (folha.estado || '') + (folha.incluir ? '' : ' fora');
        var respostas = '';
        if (r) {
            respostas = '<div class="lt-respostas">' + r.itens.map(function (it, i) {
                if (it.situacao === 'discursiva') return '<span class="lt-r disc" title="Questão ' + it.n + ': dissertativa (correção no caderno)">' + it.n + 'D</span>';
                var cls = it.duvida ? 'duvida' : it.situacao;
                var titulo = 'Questão ' + it.n + ' · gabarito ' + it.gabarito + (it.duvida ? ' · leitura em dúvida' : '');
                return '<label class="lt-q"><small>' + it.n + '</small><input class="lt-r ' + cls + '" value="' + esc(it.marcado) + '" maxlength="5" ' +
                    'data-i="' + i + '" title="' + titulo + '" aria-label="' + titulo + '" placeholder="·"' + (bloqueada ? ' disabled' : '') + '></label>';
            }).join('') + '</div>';
        } else if (folha.erro) {
            respostas = '<p class="lt-erro">' + esc(folha.erro) + '</p>';
        } else if (folha.estado === 'escolher') {
            respostas = '<p class="lt-erro ambar">O QR Code não foi lido: escolha a versão impressa nesta folha (canto inferior direito).</p>';
        }
        tr.innerHTML =
            '<td><input type="checkbox" data-incluir aria-label="Incluir esta folha"' + (folha.incluir ? ' checked' : '') +
                (bloqueada || folha.estado === 'erro' || !folha.gabarito ? ' disabled' : '') + '></td>' +
            '<td class="lt-folha"><button type="button" class="lt-mini" data-ver aria-label="Ampliar a folha">' +
                (folha.thumb ? '<img src="' + folha.thumb + '" alt="">' : '') + '</button>' +
                '<div><span class="lt-origem" title="' + esc(folha.origem) + '">' + esc(folha.origem) + '</span>' + selo(folha, r) + '</div></td>' +
            '<td><select data-versao aria-label="Versão"' + (bloqueada || folha.estado === 'erro' ? ' disabled' : '') + '>' + opcoesVersao(folha) + '</select></td>' +
            '<td><input type="text" data-aluno list="lote-alunos" maxlength="150" placeholder="Nome do aluno" value="' + esc(folha.aluno) + '"' + (bloqueada ? ' disabled' : '') + '></td>' +
            '<td><input type="text" data-matricula maxlength="40" placeholder="—" value="' + esc(folha.matricula) + '"' + (bloqueada ? ' disabled' : '') + '></td>' +
            '<td>' + respostas + '</td>' +
            '<td class="num">' + (r ? '<b>' + fmt(r.nota) + '</b><small> / ' + fmt(notaMax()) + '</small><small class="lt-acertos">' + r.acertos + ' acerto' + (r.acertos === 1 ? '' : 's') + '</small>' : '—') + '</td>';
        return tr;
    }

    function desenharTabela() {
        el.linhas.innerHTML = '';
        folhas.forEach(function (f) {
            if (!f.thumb && f.canvas) {
                var cores = {};
                if (f.gabarito) f.gabarito.questoes.forEach(function (q) {
                    if (q.correta !== null) cores[q.n] = { gabarito: q.correta, marcada: '#2563eb' };
                });
                f.thumb = miniatura(f.canvas, f.leitura, cores);
            }
            el.linhas.appendChild(linha(f));
        });
        atualizarContadores();
    }

    function atualizarLinha(folha) {
        var antiga = el.linhas.querySelector('tr[data-id="' + folha.id + '"]');
        if (antiga) antiga.replaceWith(linha(folha));
        atualizarContadores();
    }

    function nomesRepetidos() {
        var vistos = {}, rep = {};
        folhas.forEach(function (f) {
            var n = (f.aluno || '').trim().toLowerCase();
            if (!n || !f.incluir) return;
            if (vistos[n]) rep[n] = true;
            vistos[n] = true;
        });
        return rep;
    }

    function atualizarContadores() {
        var ok = folhas.filter(function (f) { return f.estado === 'ok' && f.incluir; });
        var duvidas = ok.filter(function (f) { return calcular(f).duvidas; }).length;
        var problemas = folhas.filter(function (f) { return f.estado === 'erro' || f.estado === 'outra' || f.estado === 'escolher'; }).length;
        var salvas = folhas.filter(function (f) { return f.estado === 'salva'; }).length;
        var semNome = ok.filter(function (f) { return !(f.aluno || '').trim(); }).length;
        el.contadores.innerHTML =
            '<span class="pv-selo">' + folhas.length + ' folha' + (folhas.length === 1 ? '' : 's') + '</span>' +
            (ok.length ? '<span class="pv-selo verde">' + ok.length + ' para salvar</span>' : '') +
            (duvidas ? '<span class="pv-selo ambar">' + duvidas + ' com dúvida</span>' : '') +
            (semNome ? '<span class="pv-selo cinza">' + semNome + ' sem nome</span>' : '') +
            (problemas ? '<span class="pv-selo vermelho">' + problemas + ' com problema</span>' : '') +
            (salvas ? '<span class="pv-selo verde"><i class="fas fa-check"></i> ' + salvas + ' salva' + (salvas === 1 ? '' : 's') + '</span>' : '');
        el.salvar.disabled = !ok.length || ocupado;
        el.salvar.innerHTML = '<i class="fas fa-floppy-disk" aria-hidden="true"></i> Salvar ' + (ok.length || '') + ' folha' + (ok.length === 1 ? '' : 's');
        var rep = nomesRepetidos();
        el.linhas.querySelectorAll('input[data-aluno]').forEach(function (inp) {
            inp.classList.toggle('repetido', !!rep[(inp.value || '').trim().toLowerCase()]);
            inp.title = rep[(inp.value || '').trim().toLowerCase()] ? 'Este nome aparece em mais de uma folha' : '';
        });
    }

    function folhaDa(alvo) { var tr = alvo.closest('tr[data-id]'); return tr && folhas.find(function (f) { return String(f.id) === tr.dataset.id; }); }

    el.linhas.addEventListener('input', function (ev) {
        var f = folhaDa(ev.target); if (!f) return;
        if (ev.target.matches('[data-aluno]')) { f.aluno = ev.target.value; atualizarContadores(); }
        if (ev.target.matches('[data-matricula]')) f.matricula = ev.target.value;
    });
    el.linhas.addEventListener('change', function (ev) {
        var f = folhaDa(ev.target); if (!f) return;
        var t = ev.target;
        if (t.matches('[data-incluir]')) { f.incluir = t.checked; t.closest('tr').classList.toggle('fora', !f.incluir); atualizarContadores(); }
        if (t.matches('[data-versao]')) {
            f.codigo = t.value || null; f.marcacoes = null; f.thumb = null;
            if (!f.codigo) { f.estado = 'escolher'; f.incluir = false; f.gabarito = null; atualizarLinha(f); return; }
            f.estado = 'ok'; f.incluir = true; f.erro = '';
            aplicarGabarito(f).then(function () { refazerMiniatura(f); atualizarLinha(f); });
        }
        if (t.matches('input.lt-r')) {
            var i = parseInt(t.dataset.i, 10);
            var letras = {}; String(t.value || '').toUpperCase().split('').forEach(function (c) { if (LETRAS.indexOf(c) >= 0) letras[c] = 1; });
            var novo = Object.keys(letras).sort().join('');
            var antes = f.marcacoes[i];
            f.marcacoes[i] = novo;
            if (novo !== antes) {
                f.ajustes = f.marcacoes.reduce(function (s, m, k) { return s + (m !== f.lidas[k] ? 1 : 0); }, 0);
            }
            var foco = i;
            atualizarLinha(f);
            var prox = el.linhas.querySelector('tr[data-id="' + f.id + '"] input.lt-r[data-i="' + (foco + 1) + '"]');
            if (prox && document.activeElement === document.body) prox.focus();
        }
    });
    el.linhas.addEventListener('keydown', function (ev) {
        if (!ev.target.matches('input.lt-r')) return;
        if (ev.key === 'Enter') { ev.preventDefault(); ev.target.blur(); }
    });
    el.linhas.addEventListener('click', function (ev) {
        var b = ev.target.closest('[data-ver]'); if (!b) return;
        var f = folhaDa(b); if (!f || !f.thumb) return;
        el.zoomImg.src = f.thumb; el.zoomImg.alt = 'Folha: ' + f.origem;
        if (el.zoom.showModal) el.zoom.showModal(); else el.zoom.setAttribute('open', '');
    });
    el.zoom.addEventListener('click', function (ev) { if (ev.target === el.zoom) el.zoom.close(); });
    el.todas.addEventListener('change', function () {
        folhas.forEach(function (f) { if (f.estado === 'ok') f.incluir = el.todas.checked; });
        desenharTabela();
    });
    el.notaMax.addEventListener('change', function () { el.notaMax.value = notaMax(); desenharTabela(); });

    function refazerMiniatura(f) {
        if (!f.canvas) return;
        var cores = {};
        if (f.gabarito) f.gabarito.questoes.forEach(function (q) { if (q.correta !== null) cores[q.n] = { gabarito: q.correta, marcada: '#2563eb' }; });
        f.thumb = miniatura(f.canvas, f.leitura, cores);
    }

    /* ---------- fila ---------- */
    function receber(lista) {
        var arquivos = Array.prototype.slice.call(lista || []).filter(function (a) {
            return /^image\//.test(a.type) || a.type === 'application/pdf' || /\.(pdf|jpe?g|png|webp|heic)$/i.test(a.name);
        });
        if (!arquivos.length) { aviso('Escolha imagens (JPG, PNG) ou PDF.', 'erro'); return; }
        if (ocupado) { aviso('Espere terminar a leitura atual.', 'ambar'); return; }
        ocupado = true;
        el.progresso.hidden = false; el.revisao.hidden = false; el.resultado.hidden = true; aviso('');
        var paginas = [], falhas = [];
        el.progressoTxt.textContent = 'Abrindo os arquivos…';
        arquivos.reduce(function (p, arq) {
            return p.then(function () {
                return paginasDoArquivo(arq).then(function (ps) { paginas = paginas.concat(ps); })
                    .catch(function (e) { falhas.push(arq.name + ': ' + (e && e.message ? e.message : 'não abriu')); });
            });
        }, Promise.resolve()).then(function () {
            var vagas = limite - folhas.length;
            if (paginas.length > vagas) {
                falhas.push('Só cabem ' + limite + ' folhas por vez: ' + (paginas.length - Math.max(0, vagas)) + ' página(s) ficaram de fora. Salve estas e envie o resto depois.');
                paginas = paginas.slice(0, Math.max(0, vagas));
            }
            var feitas = 0;
            return paginas.reduce(function (p, pagina) {
                return p.then(function () {
                    el.progressoTxt.textContent = 'Lendo ' + (feitas + 1) + ' de ' + paginas.length + '…';
                    el.barra.style.width = Math.round(feitas * 100 / paginas.length) + '%';
                    return espera().then(function () { return processarPagina(pagina); })
                        .then(aplicarGabarito)
                        .then(function (f) {
                            folhas.push(f);
                            el.linhas.appendChild(linha(f));
                            var cores = {};
                            if (f.gabarito) f.gabarito.questoes.forEach(function (q) { if (q.correta !== null) cores[q.n] = { gabarito: q.correta, marcada: '#2563eb' }; });
                            f.thumb = miniatura(f.canvas, f.leitura, cores);
                            if (folhas.length > 60) f.canvas = null;   // muitas folhas: guarda só a miniatura
                            atualizarLinha(f);
                        })
                        .catch(function (e) { falhas.push(pagina.origem + ': ' + (e && e.message ? e.message : 'falhou')); })
                        .then(function () { feitas++; });
                });
            }, Promise.resolve()).then(function () {
                el.barra.style.width = '100%';
                el.progressoTxt.textContent = paginas.length + ' página' + (paginas.length === 1 ? '' : 's') + ' lida' + (paginas.length === 1 ? '' : 's') + '.';
            });
        }).then(function () {
            ocupado = false;
            atualizarContadores();
            if (falhas.length) aviso(falhas.join(' · '), 'erro');
            var primeiro = el.linhas.querySelector('input[data-aluno]:not([disabled])');
            if (primeiro && !primeiro.value) primeiro.focus();
        });
    }

    el.arquivos.addEventListener('change', function () { receber(el.arquivos.files); el.arquivos.value = ''; });
    ['dragenter', 'dragover'].forEach(function (t) {
        el.soltar.addEventListener(t, function (ev) { ev.preventDefault(); el.soltar.classList.add('sobre'); });
    });
    ['dragleave', 'drop'].forEach(function (t) {
        el.soltar.addEventListener(t, function (ev) { ev.preventDefault(); el.soltar.classList.remove('sobre'); });
    });
    el.soltar.addEventListener('drop', function (ev) { receber(ev.dataTransfer && ev.dataTransfer.files); });

    /* ---------- salvar ---------- */
    el.salvar.addEventListener('click', function () {
        var envio = folhas.filter(function (f) { return f.estado === 'ok' && f.incluir; });
        if (!envio.length) return;
        var semNome = envio.filter(function (f) { return !(f.aluno || '').trim(); }).length;
        var duvidas = envio.filter(function (f) { return calcular(f).duvidas; }).length;
        var perguntas = [];
        if (semNome) perguntas.push(semNome + ' folha(s) sem o nome do aluno');
        if (duvidas) perguntas.push(duvidas + ' folha(s) com leitura em dúvida não conferida');
        if (perguntas.length && !confirm('Há ' + perguntas.join(' e ') + '. Salvar mesmo assim?')) return;
        ocupado = true; el.salvar.disabled = true; aviso('Salvando…');
        fetch(raiz.dataset.urlSalvar, {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf(), 'Accept': 'application/json' },
            body: JSON.stringify({ nota_maxima: notaMax(), folhas: envio.map(function (f) {
                return { codigo: f.codigo, aluno: (f.aluno || '').trim(), matricula: (f.matricula || '').trim(), marcacoes: f.marcacoes, ajustes: f.ajustes };
            }) })
        }).then(function (r) { return r.json().then(function (j) { if (!r.ok || !j.ok) throw new Error(j.erro || 'Não foi possível salvar.'); return j; }); })
            .then(function (j) {
                j.salvas.forEach(function (s) { var f = envio[s.indice]; if (f) { f.estado = 'salva'; f.incluir = false; } });
                j.recusadas.forEach(function (s) { var f = envio[s.indice]; if (f) { f.estado = 'outra'; f.erro = s.erro; f.incluir = false; } });
                ocupado = false;
                desenharTabela();
                aviso('');
                el.resultado.hidden = false;
                el.resultado.innerHTML = '<i class="fas fa-circle-check" aria-hidden="true"></i><div><b>' + j.salvas.length + ' folha' + (j.salvas.length === 1 ? '' : 's') +
                    ' salva' + (j.salvas.length === 1 ? '' : 's') + '.</b>' + (j.recusadas.length ? ' ' + j.recusadas.length + ' recusada(s).' : '') +
                    ' A prova tem ' + j.total + ' folha(s) corrigida(s).</div>' +
                    '<a class="btn btn-primary btn-sm" href="' + j.url_relatorio + '"><i class="fas fa-chart-column"></i> Ver o relatório</a>' +
                    '<a class="btn btn-secondary btn-sm" href="' + j.url_correcoes + '">Folhas corrigidas</a>';
            })
            .catch(function (e) { ocupado = false; atualizarContadores(); aviso(e.message, 'erro'); });
    });

    el.limpar.addEventListener('click', function () {
        if (folhas.some(function (f) { return f.estado === 'ok' && f.incluir; }) && !confirm('Descartar as folhas lidas que ainda não foram salvas?')) return;
        folhas = []; el.linhas.innerHTML = ''; el.revisao.hidden = true; el.progresso.hidden = true; el.resultado.hidden = true; aviso('');
    });

    window.addEventListener('beforeunload', function (ev) {
        if (folhas.some(function (f) { return f.estado === 'ok' && f.incluir; })) { ev.preventDefault(); ev.returnValue = ''; }
    });
})();
