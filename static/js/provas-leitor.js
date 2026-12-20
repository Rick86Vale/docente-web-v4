/* Leitor de gabarito pelo celular do professor (provas/leitor.html).
 * A) QR Code -> gabarito oficial da versão  B) enquadrar as 4 marcas e ler as bolinhas (provas-omr.js)
 * C) nota, espelho questão a questão com correção manual, salvar e seguir para a próxima folha.
 * QR Code: BarcodeDetector do navegador (Chrome/Android). Sem ele (ex.: iPhone), a câmera nativa abre o
 * link impresso no QR (leitor/<código>/), ou o professor digita/escolhe o código. Câmera ao vivo exige HTTPS;
 * sem ela, "Usar uma foto" abre a câmera do sistema e a leitura é a mesma. */
(function () {
    'use strict';
    var raiz = document.getElementById('leitor');
    if (!raiz || !window.LeitorOMR) return;

    var $ = function (sel) { return raiz.querySelector(sel); };
    var token = raiz.querySelector('input[name=csrfmiddlewaretoken]').value;
    var LETRAS = 'ABCDE', G = LeitorOMR.geometria;
    var el = {
        app: $('[data-app]'), desktop: $('[data-desktop]'), aviso: $('[data-aviso]'), camera: $('[data-camera]'),
        video: $('[data-video]'), miraQr: $('[data-mira-qr]'), guia: $('[data-guia]'), status: $('[data-status]'),
        lanterna: $('[data-lanterna]'), rotulo: $('[data-versao-rotulo]'), notaMax: $('[data-nota-max]'),
        gabResumo: $('[data-gab-resumo]'), auto: $('[data-auto]'), espelho: $('[data-espelho]'),
        nota: $('[data-nota]'), notaMaxTxt: $('[data-nota-max-txt]'), notaMeta: $('[data-nota-meta]'),
        contagem: $('[data-contagem]'), duvidas: $('[data-duvidas]'), conferencia: $('[data-conferencia]'),
        aluno: $('[data-aluno]'), matricula: $('[data-matricula]'), linkCorrecoes: $('[data-link-correcoes]')
    };
    var estado = { etapa: 'a', gabarito: null, stream: null, detector: null, laco: null, estaveis: 0, ultimo: null,
                   ocupado: false, leitura: null, marcacoes: [], duvidas: {}, ajustes: 0, salvo: false, ultimoQr: 0 };

    /* ---------- só no celular ---------- */
    var celular = (window.matchMedia('(pointer: coarse)').matches || navigator.maxTouchPoints > 1) &&
        Math.min(screen.width, screen.height) <= 1100;
    if (!celular && sessionStorage.getItem('leitor.forcar') !== '1') {
        el.desktop.hidden = false; el.app.hidden = true;
        $('[data-forcar]').addEventListener('click', function () {
            sessionStorage.setItem('leitor.forcar', '1'); location.reload();
        });
        return;
    }

    /* ---------- utilidades ---------- */
    function aviso(texto, tipo) {
        el.aviso.hidden = !texto; el.aviso.textContent = texto || '';
        el.aviso.className = 'lt-aviso' + (tipo ? ' ' + tipo : '');
    }
    function vibrar(ms) { if (navigator.vibrate) navigator.vibrate(ms); }
    function numero(v) { return Number(String(v).replace(',', '.')); }
    function fmt(v) { return (Math.round(v * 100) / 100).toLocaleString('pt-BR', { maximumFractionDigits: 2 }); }
    function extrairCodigo(texto) {
        var m = /P\d{4}[A-Z0-9]{4}-\d{2}/i.exec(texto || '');
        return m ? m[0].toUpperCase() : null;
    }
    function notaMax() {
        var v = numero(el.notaMax.value);
        return v > 0 && v <= 1000 ? v : 10;
    }
    el.notaMax.value = localStorage.getItem('leitor.notaMax') || '10';
    el.notaMax.addEventListener('change', function () {
        localStorage.setItem('leitor.notaMax', String(notaMax()));
        if (estado.etapa === 'c') atualizarResultado();
    });

    function irPara(etapa) {
        estado.etapa = etapa;
        raiz.querySelectorAll('[data-etapa]').forEach(function (s) { s.hidden = s.dataset.etapa !== etapa; });
        raiz.querySelectorAll('[data-passo]').forEach(function (p) {
            p.className = p.dataset.passo === etapa ? 'atual' : (p.dataset.passo < etapa ? 'feito' : '');
        });
        var comCamera = etapa !== 'c' && !!estado.stream;
        el.camera.hidden = !comCamera;
        el.miraQr.hidden = etapa !== 'a';
        el.guia.hidden = etapa !== 'b';
        el.status.textContent = '';
        pararLaco();
        if (comCamera) iniciarLaco();
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    /* ---------- câmera ---------- */
    function abrirCamera() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            aviso(window.isSecureContext === false
                ? 'A câmera ao vivo só funciona em endereço seguro (https). Use “Usar uma foto” — a leitura é a mesma — ou leia o QR Code com a câmera do celular.'
                : 'Este navegador não dá acesso à câmera ao vivo. Use “Usar uma foto” ou digite o código da versão.', 'ambar');
            return Promise.resolve(false);
        }
        if (estado.stream) return Promise.resolve(true);
        return navigator.mediaDevices.getUserMedia({
            audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } }
        }).then(function (stream) {
            estado.stream = stream;
            el.video.srcObject = stream;
            var trilha = stream.getVideoTracks()[0], cap = trilha.getCapabilities ? trilha.getCapabilities() : {};
            el.lanterna.hidden = !cap.torch;
            aviso('');
            return el.video.play().catch(function () {}).then(function () { return true; });
        }).catch(function (erro) {
            aviso(erro && erro.name === 'NotAllowedError'
                ? 'Permissão da câmera negada. Libere a câmera para este site nas configurações do navegador, ou use “Usar uma foto”.'
                : 'Não foi possível abrir a câmera traseira. Use “Usar uma foto”.', 'ambar');
            return false;
        });
    }
    function fecharCamera() {
        pararLaco();
        if (estado.stream) estado.stream.getTracks().forEach(function (t) { t.stop(); });
        estado.stream = null;
    }
    window.addEventListener('pagehide', fecharCamera);
    document.addEventListener('visibilitychange', function () {
        if (document.hidden) fecharCamera();
        else if (estado.etapa !== 'c' && (estado.etapa === 'b' || estado.detector)) abrirCamera().then(function (ok) { if (ok) irPara(estado.etapa); });
    });
    el.lanterna.addEventListener('click', function () {
        if (!estado.stream) return;
        var ligar = el.lanterna.getAttribute('aria-pressed') !== 'true';
        estado.stream.getVideoTracks()[0].applyConstraints({ advanced: [{ torch: ligar }] }).then(function () {
            el.lanterna.setAttribute('aria-pressed', String(ligar));
        }).catch(function () {});
    });

    if ('BarcodeDetector' in window) {
        try { estado.detector = new window.BarcodeDetector({ formats: ['qr_code'] }); } catch (e) { estado.detector = null; }
    }
    if (!estado.detector) {
        $('[data-dica-qr]').innerHTML = 'Este navegador não lê QR Code por aqui. Use a <b>câmera do próprio celular</b> no QR Code da folha — o link abre esta tela já na versão certa — ou digite o código abaixo.';
        $('[data-manual]').open = true;
        $('[data-abrir-camera]').hidden = true;
    }

    /* Retângulo do guia (centros das 4 marcas) em pixels do vídeo. O vídeo aparece com object-fit: cover. */
    function guiaNoVideo() {
        var vw = el.video.videoWidth, vh = el.video.videoHeight;
        if (!vw || !vh) return null;
        var caixa = el.camera.getBoundingClientRect(), g = el.guia.getBoundingClientRect();
        var esc = Math.max(caixa.width / vw, caixa.height / vh);
        var ox = (caixa.width - vw * esc) / 2, oy = (caixa.height - vh * esc) / 2;
        function conv(x, y) { return [(x - caixa.left - ox) / esc, (y - caixa.top - oy) / esc]; }
        var a = conv(g.left, g.top), b = conv(g.right, g.bottom);
        return { x: a[0], y: a[1], w: b[0] - a[0], h: b[1] - a[1], vw: vw, vh: vh };
    }

    /* Recorte do quadro: o guia com folga de 14% (o professor não precisa acertar em cheio). */
    function recortar(maxLado) {
        var gv = guiaNoVideo();
        if (!gv) return null;
        var folga = 0.14, x = Math.max(0, gv.x - gv.w * folga), y = Math.max(0, gv.y - gv.h * folga);
        var x2 = Math.min(gv.vw, gv.x + gv.w * (1 + folga)), y2 = Math.min(gv.vh, gv.y + gv.h * (1 + folga));
        var w = x2 - x, h = y2 - y, esc = Math.min(1, maxLado / Math.max(w, h));
        var c = document.createElement('canvas');
        c.width = Math.round(w * esc); c.height = Math.round(h * esc);
        var ctx = c.getContext('2d', { willReadFrequently: true });
        ctx.drawImage(el.video, x, y, w, h, 0, 0, c.width, c.height);
        var dica = [[gv.x, gv.y], [gv.x + gv.w, gv.y], [gv.x, gv.y + gv.h], [gv.x + gv.w, gv.y + gv.h]]
            .map(function (p) { return [(p[0] - x) * esc, (p[1] - y) * esc]; });
        return { canvas: c, ctx: ctx, dica: dica };
    }

    var geracaoLaco = 0;
    function pararLaco() { geracaoLaco++; if (estado.laco) clearTimeout(estado.laco); estado.laco = null; }
    function iniciarLaco() {
        pararLaco();
        var minha = geracaoLaco;
        var passo = function () {
            estado.laco = setTimeout(function () {
                var p = estado.etapa === 'a' ? lerQr() : (estado.etapa === 'b' ? verMarcas() : null);
                Promise.resolve(p).then(function () { if (minha === geracaoLaco && estado.etapa !== 'c') passo(); });
            }, estado.etapa === 'a' ? 220 : 330);
        };
        passo();
    }

    /* ---------- Etapa A: QR Code ---------- */
    function lerQr() {
        if (!estado.detector || el.video.readyState < 2) return null;
        return estado.detector.detect(el.video).then(function (achados) {
            for (var i = 0; i < achados.length; i++) {
                var codigo = extrairCodigo(achados[i].rawValue);
                if (codigo) { vibrar(40); carregar(codigo); return; }
            }
        }).catch(function () {});
    }

    function carregar(codigo, silencioso) {
        codigo = extrairCodigo(codigo);
        if (!codigo) { aviso('Código inválido. Ele tem o formato P2612X3N3-01 (impresso abaixo do QR Code).', 'erro'); return Promise.resolve(); }
        pararLaco();
        return fetch(raiz.dataset.urlBase + encodeURIComponent(codigo) + '/gabarito/', {
            credentials: 'same-origin', headers: { 'Accept': 'application/json' }
        }).then(function (r) {
            if (r.redirected || (r.headers.get('Content-Type') || '').indexOf('json') < 0) throw new Error('login');
            return r.json();
        }).then(function (dados) {
            if (!dados.ok) { aviso(dados.erro, 'erro'); if (estado.etapa !== 'c') iniciarLaco(); return; }
            var trocou = estado.gabarito && estado.gabarito.codigo !== dados.codigo;
            estado.gabarito = dados;
            el.rotulo.textContent = dados.codigo + ' · ' + dados.prova.titulo;
            el.linkCorrecoes.href = dados.prova.url_correcoes; el.linkCorrecoes.hidden = false;
            resumoGabarito();
            history.replaceState(null, '', raiz.dataset.urlBase + dados.codigo + '/');
            if (!silencioso) aviso(trocou ? 'Versão trocada para ' + dados.codigo + ' (QR Code desta folha).' : '', trocou ? 'ok' : '');
            if (!dados.objetivas) aviso('Esta versão não tem questões objetivas com gabarito: não há bolinhas para corrigir.', 'ambar');
            abrirCamera().then(function () { irPara('b'); });
        }).catch(function (e) {
            aviso(e.message === 'login' ? 'Sua sessão expirou. Entre de novo como professor e leia o QR Code outra vez.'
                : 'Sem conexão com o servidor. Confira a internet e tente de novo.', 'erro');
            if (estado.etapa !== 'c') iniciarLaco();
        });
    }

    function resumoGabarito() {
        var g = estado.gabarito, disc = g.questoes.filter(function (q) { return q.tipo === 'D'; }).length;
        el.gabResumo.innerHTML = '';
        var t = document.createElement('div');
        t.innerHTML = '<b class="lt-cod"></b><span class="lt-titulo"></span><span class="lt-mudo"></span>';
        t.children[0].textContent = g.codigo;
        t.children[1].textContent = g.prova.titulo;
        t.children[2].textContent = g.total + ' questões · ' + g.objetivas + ' objetiva' + (g.objetivas === 1 ? '' : 's') +
            (disc ? ' · ' + disc + ' discursiva' + (disc === 1 ? '' : 's') + ' (fora da leitura)' : '') +
            ' · cada objetiva vale ' + fmt(notaMax() / Math.max(1, g.objetivas)) +
            (g.salvas ? ' · ' + g.salvas + ' folha' + (g.salvas === 1 ? '' : 's') + ' salva' + (g.salvas === 1 ? '' : 's') : '');
        el.gabResumo.appendChild(t);
    }

    $('[data-abrir-camera]').addEventListener('click', function () {
        abrirCamera().then(function (ok) { if (ok) irPara(estado.etapa); });
    });
    $('[data-form-codigo]').addEventListener('submit', function (e) {
        e.preventDefault(); carregar($('[data-codigo-input]').value);
    });
    var escolha = $('[data-escolha]');
    if (escolha) escolha.addEventListener('change', function () { if (escolha.value) carregar(escolha.value); });
    $('[data-trocar-versao]').addEventListener('click', function () { irPara('a'); });

    /* ---------- Etapa B: marcas ao vivo + captura ---------- */
    function verMarcas() {
        if (el.video.readyState < 2 || estado.ocupado) return null;
        // De tempos em tempos procura também o QR Code: folha de outra versão troca o gabarito sozinha
        var agora = Date.now();
        if (estado.detector && agora - estado.ultimoQr > 1500) {
            estado.ultimoQr = agora;
            estado.detector.detect(el.video).then(function (achados) {
                var codigo = achados.length ? extrairCodigo(achados[0].rawValue) : null;
                if (codigo && estado.gabarito && codigo !== estado.gabarito.codigo && estado.etapa === 'b') carregar(codigo);
            }).catch(function () {});
        }
        var rec = recortar(640);
        if (!rec) return null;
        var r = LeitorOMR.ler(rec.ctx.getImageData(0, 0, rec.canvas.width, rec.canvas.height), { soMarcas: true, dica: rec.dica });
        el.guia.classList.toggle('achou', !!r.ok);
        if (!r.ok) {
            estado.estaveis = 0; estado.ultimo = null;
            el.status.textContent = 'Procurando as 4 marcas…';
            return null;
        }
        var lado = rec.canvas.width, mov = estado.ultimo ? Math.max.apply(null, r.marcas.map(function (p, i) {
            return Math.hypot(p[0] - estado.ultimo[i][0], p[1] - estado.ultimo[i][1]);
        })) / lado : 1;
        estado.ultimo = r.marcas;
        estado.estaveis = mov < 0.02 ? estado.estaveis + 1 : 0;
        el.status.textContent = estado.estaveis ? 'Marcas encontradas · segure firme…' : 'Marcas encontradas';
        if (el.auto.checked && estado.estaveis >= 2) capturar();
        return null;
    }

    function opcoesLeitura() {
        var g = estado.gabarito;
        return { total: g.total, alternativas: g.questoes.map(function (q) { return q.tipo === 'D' ? 5 : (q.alternativas || 5); }) };
    }

    function capturar() {
        if (!estado.gabarito || estado.ocupado) return;
        var rec = recortar(1600);
        if (!rec) { aviso('A câmera ainda não está pronta.', 'ambar'); return; }
        processar(rec.canvas, rec.ctx, rec.dica);
    }

    function processar(canvas, ctx, dica) {
        estado.ocupado = true;
        el.status.textContent = 'Lendo as bolinhas…';
        setTimeout(function () {
            var op = opcoesLeitura(); op.dica = dica;
            var r = LeitorOMR.ler(ctx.getImageData(0, 0, canvas.width, canvas.height), op);
            if (!r.ok && dica) { op.dica = null; r = LeitorOMR.ler(ctx.getImageData(0, 0, canvas.width, canvas.height), op); }
            estado.ocupado = false;
            if (!r.ok) {
                vibrar([30, 60, 30]);
                aviso('Não encontrei os 4 quadrados pretos da grade. Enquadre a grade inteira, sem cortar os cantos, com boa luz e sem reflexo.', 'erro');
                estado.estaveis = 0;
                return;
            }
            if (r.contraste < 60) aviso('Foto com pouco contraste: confira com atenção as questões marcadas como dúvida.', 'ambar');
            else aviso('');
            vibrar(70);
            estado.leitura = { canvas: canvas, r: r };
            estado.marcacoes = r.questoes.map(function (q) { return q.letras; });
            estado.duvidas = {};
            r.questoes.forEach(function (q) { if (q.duvida) estado.duvidas[q.n] = true; });
            estado.ajustes = 0; estado.salvo = false;
            el.aluno.value = ''; el.matricula.value = '';
            irPara('c');
            atualizarResultado(true);
        }, 30);
    }

    $('[data-capturar]').addEventListener('click', function () {
        if (!estado.stream) {
            abrirCamera().then(function (ok) { if (ok) irPara('b'); else $('[data-foto]').click(); });
            return;
        }
        capturar();
    });
    $('[data-foto]').addEventListener('change', function (e) {
        var arquivo = e.target.files && e.target.files[0];
        if (!arquivo || !estado.gabarito) return;
        var img = new Image(), url = URL.createObjectURL(arquivo);
        img.onload = function () {
            var esc = Math.min(1, 1800 / Math.max(img.width, img.height)), c = document.createElement('canvas');
            c.width = Math.round(img.width * esc); c.height = Math.round(img.height * esc);
            var ctx = c.getContext('2d', { willReadFrequently: true });
            ctx.drawImage(img, 0, 0, c.width, c.height);
            URL.revokeObjectURL(url);
            e.target.value = '';
            processar(c, ctx, null);
        };
        img.onerror = function () { aviso('Não consegui abrir essa imagem.', 'erro'); };
        img.src = url;
    });

    /* ---------- Etapa C: resultado, espelho e ajustes ---------- */
    function calcular() {
        var g = estado.gabarito, objetivas = g.questoes.filter(function (q) { return q.tipo !== 'D' && q.correta !== null; });
        var valor = objetivas.length ? notaMax() / objetivas.length : 0;
        var res = { acertos: 0, erros: 0, brancos: 0, anuladas: 0, itens: [] };
        g.questoes.forEach(function (q, i) {
            var m = estado.marcacoes[i] || '', s;
            if (q.tipo === 'D' || q.correta === null) s = q.tipo === 'D' ? 'discursiva' : 'sem_gabarito';
            else if (!m) s = 'branco';
            else if (m.length > 1) s = 'anulada';
            else s = m === LETRAS[q.correta] ? 'acerto' : 'erro';
            if (res[s + 's'] !== undefined) res[s + 's']++;
            res.itens.push({ q: q, marcado: m, situacao: s });
        });
        res.nota = Math.round(valor * res.acertos * 100) / 100;
        res.objetivas = objetivas.length;
        return res;
    }

    var ROTULO = { acerto: 'Certa', erro: 'Errada', branco: 'Em branco', anulada: 'Anulada (dupla)', discursiva: 'Discursiva', sem_gabarito: 'Sem gabarito' };

    function atualizarResultado(redesenharFoto) {
        var res = calcular();
        el.nota.textContent = fmt(res.nota);
        el.notaMaxTxt.textContent = fmt(notaMax());
        el.notaMeta.textContent = res.acertos + ' de ' + res.objetivas + ' objetivas · ' + estado.gabarito.codigo +
            (estado.ajustes ? ' · ' + estado.ajustes + ' ajuste' + (estado.ajustes === 1 ? '' : 's') + ' manual' + (estado.ajustes === 1 ? '' : 'is') : '');
        el.contagem.innerHTML = '';
        [['acertos', 'acerto', 'Acertos'], ['erros', 'erro', 'Erros'], ['brancos', 'branco', 'Em branco'], ['anuladas', 'anulada', 'Anuladas']]
            .forEach(function (c) {
                var li = document.createElement('li'); li.className = c[1];
                li.innerHTML = '<b></b><span></span>';
                li.children[0].textContent = res[c[0]]; li.children[1].textContent = c[2];
                el.contagem.appendChild(li);
            });
        var nDuvidas = Object.keys(estado.duvidas).length;
        el.duvidas.hidden = !nDuvidas;
        el.duvidas.textContent = nDuvidas ? '⚠ ' + nDuvidas + ' quest' + (nDuvidas === 1 ? 'ão' : 'ões') +
            ' com leitura duvidosa (marca fraca ou rasura): confira as destacadas em amarelo.' : '';
        desenharEspelho(res);
        if (redesenharFoto) desenharConferencia(res);
    }

    function desenharEspelho(res) {
        var filtro = raiz.querySelector('input[name=lt-filtro]:checked').value;
        el.espelho.innerHTML = '';
        res.itens.forEach(function (it, i) {
            var q = it.q, duvida = !!estado.duvidas[q.n];
            if (filtro === 'conferir' && !(duvida || it.situacao === 'erro' || it.situacao === 'branco' || it.situacao === 'anulada')) return;
            var li = document.createElement('li');
            li.className = 'lt-q ' + it.situacao + (duvida ? ' duvida' : '');
            var n = document.createElement('span'); n.className = 'lt-q-n'; n.textContent = String(q.n).padStart(2, '0');
            li.appendChild(n);
            var bolhas = document.createElement('span'); bolhas.className = 'lt-q-bolhas';
            if (q.tipo === 'D') {
                bolhas.innerHTML = '<span class="lt-mudo">correção no caderno</span>';
            } else {
                var nAlt = q.tipo === 'CE' ? 2 : (q.alternativas || 5);
                for (var a = 0; a < 5; a++) {
                    var b = document.createElement('button');
                    b.type = 'button';
                    b.className = 'lt-b' + (it.marcado.indexOf(LETRAS[a]) >= 0 ? ' cheia' : '') + (q.correta === a ? ' gab' : '') + (a >= nAlt ? ' fora' : '');
                    b.textContent = q.tipo === 'CE' && a < 2 ? (a ? 'E' : 'C') : LETRAS[a];
                    b.setAttribute('aria-pressed', String(it.marcado.indexOf(LETRAS[a]) >= 0));
                    b.setAttribute('aria-label', 'Questão ' + q.n + ', alternativa ' + LETRAS[a]);
                    b.dataset.i = i; b.dataset.a = a;
                    bolhas.appendChild(b);
                }
            }
            li.appendChild(bolhas);
            var info = document.createElement('span'); info.className = 'lt-q-info';
            var sit = document.createElement('b'); sit.textContent = ROTULO[it.situacao] + (duvida ? ' · conferir' : '');
            var gab = document.createElement('small');
            gab.textContent = q.tipo === 'D' ? q.identificador : ('Gabarito ' + (q.letra || '—') + (q.tipo === 'CE' ? (q.correta === 0 ? ' (Certo)' : ' (Errado)') : '') +
                ' · marcou ' + (it.marcado || '—'));
            info.appendChild(sit); info.appendChild(gab);
            li.appendChild(info);
            el.espelho.appendChild(li);
        });
        if (!el.espelho.children.length) {
            var vazio = document.createElement('li'); vazio.className = 'lt-q-vazio';
            vazio.textContent = 'Nenhum erro, branco ou dúvida. 🎉';
            el.espelho.appendChild(vazio);
        }
    }

    el.espelho.addEventListener('click', function (e) {
        var b = e.target.closest('.lt-b');
        if (!b) return;
        var i = +b.dataset.i, letra = LETRAS[+b.dataset.a], atual = estado.marcacoes[i] || '';
        atual = atual.indexOf(letra) >= 0 ? atual.replace(letra, '') : (atual + letra).split('').sort().join('');
        estado.marcacoes[i] = atual;
        delete estado.duvidas[estado.gabarito.questoes[i].n];
        estado.ajustes++; estado.salvo = false;
        atualizarResultado(true);
    });
    raiz.querySelectorAll('input[name=lt-filtro]').forEach(function (r) {
        r.addEventListener('change', function () { desenharEspelho(calcular()); });
    });

    function desenharConferencia(res) {
        var L = estado.leitura;
        if (!L) return;
        var c = el.conferencia, ctx = c.getContext('2d');
        c.width = L.canvas.width; c.height = L.canvas.height;
        ctx.drawImage(L.canvas, 0, 0);
        var cores = {};
        res.itens.forEach(function (it) {
            cores[it.q.n] = { gabarito: it.q.correta, marcada: it.situacao === 'acerto' ? '#16a34a' : (it.situacao === 'erro' || it.situacao === 'anulada') ? '#dc2626' : '#2563eb' };
        });
        var r = L.r, copia = { ok: true, H: r.H, mmPx: r.mmPx, marcas: r.marcas, questoes: res.itens.map(function (it) {
            return { n: it.q.n, marcadas: it.marcado.split('').map(function (l) { return LETRAS.indexOf(l); }) };
        }) };
        LeitorOMR.desenhar(ctx, copia, cores);
    }

    var salvando = null;   // envio em andamento: um segundo toque não grava a folha de novo
    function salvar() {
        if (estado.salvo) return Promise.resolve(true);
        if (salvando) return salvando;
        var g = estado.gabarito, botao = $('[data-salvar-proxima]');
        botao.disabled = true;
        salvando = fetch(g.url_salvar, {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRFToken': token },
            body: JSON.stringify({ marcacoes: estado.marcacoes, nota_maxima: notaMax(), aluno: el.aluno.value,
                                   matricula: el.matricula.value, ajustes: estado.ajustes })
        }).then(function (r) { return r.json(); }).then(function (d) {
            if (!d.ok) throw new Error(d.erro || 'erro');
            estado.salvo = true; g.salvas = d.salvas;
            aviso('Salvo: nota ' + fmt(numero(d.nota)) + ' · ' + d.salvas + ' folha' + (d.salvas === 1 ? '' : 's') + ' de ' + g.codigo + ' salvas.', 'ok');
            return true;
        }).catch(function () {
            aviso('Não foi possível salvar. Confira a conexão e tente de novo.', 'erro');
            return false;
        }).then(function (ok) { salvando = null; botao.disabled = false; return ok; });
        return salvando;
    }

    function proximaFolha() {
        estado.leitura = null; estado.estaveis = 0; estado.ultimo = null;
        resumoGabarito();
        abrirCamera().then(function () { irPara('b'); });
    }

    $('[data-salvar-proxima]').addEventListener('click', function () {
        salvar().then(function (ok) { if (ok) proximaFolha(); });
    });
    $('[data-proxima]').addEventListener('click', function () {
        if (!estado.salvo && !window.confirm('Este resultado ainda não foi salvo. Descartar e ler a próxima folha?')) return;
        aviso('');
        proximaFolha();
    });

    /* ---------- início ---------- */
    if (raiz.dataset.codigo) carregar(raiz.dataset.codigo, true);
    else if (estado.detector) abrirCamera().then(function (ok) { if (ok) irPara('a'); });
    else irPara('a');
})();
