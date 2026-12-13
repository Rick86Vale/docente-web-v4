/* =====================================================================
   ACESSIBILIDADE — o MESMO botão (#dw-a11y) liga e desliga o modo adequado à tela.

   Detecção (vale no momento do clique e é refeita ao redimensionar):
   - TELA PEQUENA — janela com até 768px de largura (navegador redimensionado ou celular)
     ou aparelho de toque → AMPLIAR TEXTO: cada elemento do conteúdo em Markdown
     (.markdown-body das aulas/avisos e .tutorial-content dos tutoriais) passa a ter o
     DOBRO do tamanho que já tinha (font-size = tamanho atual × 2). Em páginas sem
     Markdown (prova, quiz), vale para o conteúdo principal. A escolha fica salva no
     navegador e vale nas próximas páginas. Tocar de novo restaura os tamanhos originais.
   - TELA GRANDE com mouse → LUPA que acompanha o ponteiro.
   Ao cruzar o limite redimensionando a janela, o modo que não cabe mais é desligado.

   Como a lupa funciona: uma cópia da página (clone do <body>) é colocada dentro de um
   Shadow DOM isolado, ampliada com transform: scale() (2,5× por padrão) e deslocada para que o ponto sob o
   ponteiro fique no centro da lente. Por estar em Shadow DOM, a cópia não duplica ids nem
   aparece em document.querySelector/getElementById, não envia formulários (é "inert") e
   não executa scripts. Ela é refeita quando a página muda (MutationObserver, com limite
   de frequência) e quando o aluno digita/marca algo.

   Limitações conhecidas da lupa:
   - Conteúdo de <iframe> (vídeos do YouTube, PDFs incorporados, sites externos), <video>,
     <audio> e <embed>/<object> NÃO é ampliado: o navegador não permite copiar o que está
     dentro deles. Na lente aparece um quadro indicando "conteúdo incorporado".
     Para esses casos, use o zoom do navegador (Ctrl/Cmd e +).
   - <canvas> é copiado como imagem quando possível (não se for de outro domínio).
   - Animações e campos em foco aparecem como na última atualização da cópia (≈ 0,5 s).
   Nada disso altera a impressão (@media print) nem as travas das avaliações: o botão não
   tira o foco da janela, a cópia não dispara copiar/colar e a tecla Esc só desliga a lupa.
   ===================================================================== */
(function () {
    'use strict';
    const botao = document.getElementById('dw-a11y');
    if (!botao) return;
    const html = document.documentElement;
    // Tela pequena (janela estreita ou toque) → ampliar texto; senão → lupa
    const telaPequena = window.matchMedia('(max-width: 768px), (hover: none), (pointer: coarse)');
    const CHAVE = 'dw-a11y-ampliado';

    function rotular() {
        const ativo = botao.getAttribute('aria-pressed') === 'true';
        const rot = botao.querySelector('.a11y-rotulo');
        if (!telaPequena.matches) {
            if (rot) rot.textContent = ativo ? 'Fechar lupa' : 'Lupa';
            botao.setAttribute('aria-label', ativo ? 'Desligar a lupa (ou tecle Esc)' : 'Ligar a lupa que amplia o conteúdo sob o ponteiro do mouse');
            botao.title = ativo ? 'Desligar a lupa (Esc)' : 'Lupa: amplia o que está sob o ponteiro';
        } else {
            if (rot) rot.textContent = ativo ? 'Normal' : 'Ampliar';
            botao.setAttribute('aria-label', ativo ? 'Voltar o texto ao tamanho normal' : 'Dobrar o tamanho do texto');
            botao.title = ativo ? 'Voltar o texto ao tamanho normal' : 'Dobrar o tamanho do texto';
        }
    }
    function marcar(ativo) { botao.setAttribute('aria-pressed', ativo ? 'true' : 'false'); rotular(); }

    /* ================= AMPLIAR TEXTO (tela pequena) ================= */
    const FATOR = 2;                   // cada texto fica com FATOR × o tamanho que já tinha (2 = dobro)
    const MARKDOWN = '.markdown-body, .tutorial-content';
    const IGNORAR = '.navbar, #dw-lupa, .a11y-botao, script, style, link, noscript, template';
    const originais = new Map();          // elemento → [font-size inline, prioridade] que ele tinha antes
    let ampliado = false, obsTexto = null, reaplicarTimer = null;

    // Onde aumentar: o conteúdo em Markdown; sem Markdown na página, o conteúdo principal
    function alvos() {
        const md = [...document.querySelectorAll(MARKDOWN)].filter(e => !e.parentElement.closest(MARKDOWN));
        if (md.length) return md;
        return [...document.body.children].filter(e => !e.matches(IGNORAR));
    }

    function aplicarTexto() {
        // 1º lê todos os tamanhos atuais; 2º grava (tamanho × FATOR) em px fixos em cada elemento.
        // Ler antes de gravar evita ampliar duas vezes filhos que herdam o tamanho (em, %).
        const lista = [];
        for (const raiz of alvos()) {
            for (const el of [raiz, ...raiz.querySelectorAll('*')]) {
                if (originais.has(el) || el.closest(IGNORAR)) continue;
                const px = parseFloat(getComputedStyle(el).fontSize);
                if (px > 0) lista.push([el, px]);
            }
        }
        for (const [el, px] of lista) {
            originais.set(el, [el.style.getPropertyValue('font-size'), el.style.getPropertyPriority('font-size')]);
            // !important no estilo inline vence até regras !important das folhas de estilo (ex.: títulos da aula)
            el.style.setProperty('font-size', `${(px * FATOR).toFixed(2)}px`, 'important');
        }
    }
    function restaurarTexto() {
        for (const [el, [antes, prioridade]] of originais) {
            if (antes) el.style.setProperty('font-size', antes, prioridade); else el.style.removeProperty('font-size');
        }
        originais.clear();
    }

    function ampliar(ligar) {
        if (ligar === ampliado) return;
        ampliado = ligar;
        html.classList.toggle('a11y-ampliado', ligar);
        try { ligar ? localStorage.setItem(CHAVE, '1') : localStorage.removeItem(CHAVE); } catch (e) {}
        if (ligar) {
            aplicarTexto();
            // Conteúdo que chega depois (próxima questão do quiz, avisos carregados...):
            // restaura e reaplica tudo, para medir os tamanhos de novo sem ampliar duas vezes.
            obsTexto = new MutationObserver(lista => {
                const novos = lista.some(m => [...m.addedNodes].some(n => n.nodeType === 1 && !(n.closest && n.closest(IGNORAR))));
                if (!novos || reaplicarTimer) return;
                reaplicarTimer = setTimeout(() => { reaplicarTimer = null; if (ampliado) { restaurarTexto(); aplicarTexto(); } }, 150);
            });
            obsTexto.observe(document.body, { childList: true, subtree: true });
        } else {
            if (obsTexto) obsTexto.disconnect();
            clearTimeout(reaplicarTimer); reaplicarTimer = null;
            restaurarTexto();
        }
        marcar(ligar);
    }

    /* ================= LUPA (mouse) ================= */
    const ZOOM_PADRAO = 2.5, ZOOM_MIN = 1.5, ZOOM_MAX = 4;   // ampliação inicial da lente (teclas + e − ajustam)
    let lente = null, raiz = null, mundo = null, ativa = false, zoom = ZOOM_PADRAO;
    let cx = -1, cy = -1, quadroPedido = false, rolaveis = [], observador = null;
    let reclonarTimer = null, ultimoClone = 0;

    function criarLente() {
        lente = document.createElement('div');
        lente.id = 'dw-lupa';
        lente.setAttribute('aria-hidden', 'true');
        raiz = lente.attachShadow({ mode: 'open' });
        document.body.appendChild(lente);
    }

    function clonar() {
        ultimoClone = Date.now();
        const estilos = [...document.querySelectorAll('link[rel="stylesheet"], style')]
            .map(e => e.cloneNode(true));
        const copia = document.body.cloneNode(true);
        rolaveis = [];
        const trocar = [], remover = [];
        // Percorre original e cópia em paralelo (mesma estrutura) para levar o estado atual
        const wo = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT);
        const wc = document.createTreeWalker(copia, NodeFilter.SHOW_ELEMENT);
        let o = wo.currentNode, c = wc.currentNode;
        while (o && c) {
            const tag = o.tagName;
            for (const at of [...c.attributes]) if (at.name.startsWith('on')) c.removeAttribute(at.name);   // nenhum handler inline roda na cópia
            if (o === lente || tag === 'SCRIPT' || tag === 'NOSCRIPT') remover.push(c);
            else if (tag === 'INPUT') { if (o.type !== 'file') { c.value = o.value; c.checked = o.checked; } }
            else if (tag === 'TEXTAREA') c.value = o.value;
            else if (tag === 'SELECT') c.selectedIndex = o.selectedIndex;
            else if (tag === 'IMG') { if (o.complete) c.loading = 'eager'; }
            else if (tag === 'CANVAS') {
                const img = document.createElement('img');
                try { img.src = o.toDataURL(); } catch (e) {}
                img.style.cssText = `width:${o.offsetWidth}px;height:${o.offsetHeight}px`;
                img.className = o.className;
                trocar.push([c, img]);
            } else if (['IFRAME', 'VIDEO', 'AUDIO', 'EMBED', 'OBJECT'].includes(tag)) {
                const r = o.getBoundingClientRect(), cs = getComputedStyle(o);
                const ph = document.createElement('div');
                ph.textContent = '▶ Conteúdo incorporado (vídeo/PDF/site) — a lupa não alcança; use Ctrl/Cmd e + para ampliar';
                ph.style.cssText = `display:${cs.display === 'inline' ? 'inline-flex' : 'flex'};align-items:center;justify-content:center;text-align:center;` +
                    `width:${r.width}px;height:${r.height}px;box-sizing:border-box;padding:12px;border-radius:${cs.borderRadius};` +
                    'background:repeating-linear-gradient(45deg,#e2e8f0,#e2e8f0 10px,#f1f5f9 10px,#f1f5f9 20px);color:#334155;font:600 14px/1.4 system-ui,sans-serif;';
                trocar.push([c, ph]);
            }
            if (o.scrollTop || o.scrollLeft || o.scrollHeight > o.clientHeight + 1 || o.scrollWidth > o.clientWidth + 1) rolaveis.push([o, c]);
            o = wo.nextNode(); c = wc.nextNode();
        }
        remover.forEach(n => n.remove());
        trocar.forEach(([velho, novo]) => velho.replaceWith(novo));
        copia.setAttribute('inert', '');
        copia.classList.remove('menu-aberto');

        const base = document.createElement('style');
        base.textContent =
            ':host{all:initial;}' +
            '.mundo{position:absolute;left:0;top:0;transform-origin:0 0;pointer-events:none;background:#fff;}' +
            '.mundo>body{margin:' + getComputedStyle(document.body).margin + ';min-height:' + document.documentElement.scrollHeight + 'px;}' +
            '.mundo *{animation:none!important;transition:none!important;caret-color:transparent!important;}' +
            '.selo{position:absolute;right:10px;bottom:10px;z-index:1;width:46px;height:46px;border-radius:50%;' +
            'display:grid;place-items:center;background:#4338ca;box-shadow:0 0 0 3px #fff,0 4px 12px rgba(15,23,42,.35);}' +
            '.selo svg{width:26px;height:26px;}';
        // Desenho da lupa no canto inferior direito da lente (fica por cima da cópia ampliada)
        const selo = document.createElement('div');
        selo.className = 'selo';
        selo.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round">' +
            '<circle cx="10" cy="10" r="6.5"/><line x1="15" y1="15" x2="21" y2="21"/>' +
            '<line x1="10" y1="7" x2="10" y2="13"/><line x1="7" y1="10" x2="13" y2="10"/></svg>';
        mundo = document.createElement('div');
        mundo.className = 'mundo';
        mundo.style.width = document.documentElement.clientWidth + 'px';
        mundo.style.background = getComputedStyle(document.documentElement).backgroundColor !== 'rgba(0, 0, 0, 0)'
            ? getComputedStyle(document.documentElement).backgroundColor : getComputedStyle(document.body).backgroundColor;
        mundo.appendChild(copia);
        raiz.replaceChildren(...estilos, base, mundo, selo);
        sincronizarRolagem();
        posicionar();
    }

    function sincronizarRolagem() {
        for (const [o, c] of rolaveis) { c.scrollTop = o.scrollTop; c.scrollLeft = o.scrollLeft; }
    }

    // Reclona com limite: no máximo ~2 vezes por segundo
    function pedirReclone() {
        if (!ativa || reclonarTimer) return;
        const espera = Math.max(120, 500 - (Date.now() - ultimoClone));
        reclonarTimer = setTimeout(() => { reclonarTimer = null; if (ativa) clonar(); }, espera);
    }

    // Elemento sob o ponteiro está num bloco fixo/grudado (menu, barra do quiz)? Então a posição
    // dele na cópia corresponde às coordenadas da janela, e não às da página rolada.
    function emBlocoFixo(el) {
        for (let n = el; n && n !== document.body && n !== html; n = n.parentElement) {
            const p = getComputedStyle(n).position;
            if (p === 'fixed' || p === 'sticky') return true;
        }
        return false;
    }

    function posicionar() {
        if (!ativa || !mundo || cx < 0) return;
        const w = lente.offsetWidth, h = lente.offsetHeight;
        lente.style.transform = `translate(${Math.round(cx - w / 2)}px, ${Math.round(cy - h / 2)}px)`;
        const fixo = emBlocoFixo(document.elementFromPoint(cx, cy));
        const px = fixo ? cx : cx + window.scrollX;
        const py = fixo ? cy : cy + window.scrollY;
        mundo.style.transform = `translate(${w / 2 - px * zoom}px, ${h / 2 - py * zoom}px) scale(${zoom})`;
        lente.classList.add('visivel');
    }
    function agendar() {
        if (quadroPedido) return;
        quadroPedido = true;
        requestAnimationFrame(() => { quadroPedido = false; posicionar(); });
    }

    const aoMover = e => { if (e.pointerType === 'touch') return; cx = e.clientX; cy = e.clientY; agendar(); };
    const aoSair = e => { if (!e.relatedTarget && lente) lente.classList.remove('visivel'); };
    const aoRolar = e => { if (e.target !== document) sincronizarRolagem(); agendar(); };
    const aoRedimensionar = () => pedirReclone();
    const aoDigitar = () => pedirReclone();
    const aoTeclar = e => {
        if (e.key === 'Escape') { lupa(false); return; }
        const campo = e.target.closest && e.target.closest('input, textarea, select, [contenteditable]');
        if (campo || e.ctrlKey || e.metaKey || e.altKey) return;
        if (e.key === '+' || e.key === '=') { zoom = Math.min(ZOOM_MAX, zoom + 0.5); agendar(); }
        else if (e.key === '-' || e.key === '_') { zoom = Math.max(ZOOM_MIN, zoom - 0.5); agendar(); }
    };

    function lupa(ligar) {
        if (ligar === ativa) return;
        ativa = ligar;
        html.classList.toggle('a11y-lupa', ligar);
        marcar(ligar);
        if (ligar) {
            if (!lente) criarLente();
            zoom = ZOOM_PADRAO;
            const r = botao.getBoundingClientRect();
            cx = r.left + r.width / 2; cy = r.bottom + 140;          // começa logo abaixo do botão
            clonar();
            document.addEventListener('pointermove', aoMover, { passive: true });
            document.addEventListener('mouseout', aoSair);
            document.addEventListener('scroll', aoRolar, { capture: true, passive: true });
            document.addEventListener('input', aoDigitar, true);
            document.addEventListener('change', aoDigitar, true);
            document.addEventListener('keydown', aoTeclar);
            window.addEventListener('resize', aoRedimensionar);
            observador = new MutationObserver(lista => {
                if (lista.some(m => m.target !== lente && !(lente && lente.contains(m.target)))) pedirReclone();
            });
            observador.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
        } else {
            document.removeEventListener('pointermove', aoMover);
            document.removeEventListener('mouseout', aoSair);
            document.removeEventListener('scroll', aoRolar, { capture: true });
            document.removeEventListener('input', aoDigitar, true);
            document.removeEventListener('change', aoDigitar, true);
            document.removeEventListener('keydown', aoTeclar);
            window.removeEventListener('resize', aoRedimensionar);
            if (observador) observador.disconnect();
            clearTimeout(reclonarTimer); reclonarTimer = null;
            if (lente) { lente.classList.remove('visivel'); raiz.replaceChildren(); }
            mundo = null; rolaveis = [];
        }
    }

    /* ================= Botão ================= */
    botao.addEventListener('click', () => {
        if (telaPequena.matches) {
            if (ativa) lupa(false);
            ampliar(!ampliado);
        } else {
            if (ampliado) ampliar(false);
            lupa(!ativa);
        }
    });
    // Redimensionou e cruzou o limite: desliga o modo que não cabe mais na tela
    telaPequena.addEventListener('change', () => {
        if (telaPequena.matches && ativa) lupa(false);
        if (!telaPequena.matches && ampliado) ampliar(false);
        rotular();
    });
    // Impressão sai sempre no tamanho normal: tira a lupa e a ampliação antes, e devolve a ampliação depois
    window.addEventListener('beforeprint', () => { if (ativa) lupa(false); if (ampliado) restaurarTexto(); });
    window.addEventListener('afterprint', () => { if (ampliado) aplicarTexto(); });

    // Ampliação escolhida numa página anterior continua valendo (só em tela pequena)
    let salvo = false;
    try { salvo = localStorage.getItem(CHAVE) === '1'; } catch (e) {}
    if (salvo && telaPequena.matches) ampliar(true); else marcar(false);
})();
