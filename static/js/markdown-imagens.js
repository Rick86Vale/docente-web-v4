/* ==========================================================================
   static/js/markdown-imagens.js — tamanho das imagens nos editores de aula

   1) DWImagens.preparar(texto): a pré-visualização ao vivo usa a biblioteca
      "marked", que não entende atributos como ![..](..){: .media }. Esta função
      converte essas imagens em <img class="media"> antes do marked, para que a
      prévia mostre o mesmo resultado da aula publicada (Python-Markdown attr_list).
      Blocos de código (``` ou ~~~) não são alterados.

   2) DWImagens.ligarBotoes(textarea, painel, aoMudar): botões Pequena / Média /
      Grande / Original que aplicam o tamanho às imagens da linha do cursor
      (ou das linhas selecionadas).
   ========================================================================== */
(function () {
    // ![alt](endereco "titulo opcional"){: atributos }
    const IMG_COM_ATRIBUTOS = /!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"([^"]*)")?\s*\)\{:?\s*([^}]*)\}/g;
    // Qualquer imagem Markdown, com ou sem {: ... } logo depois
    const IMG_MARKDOWN = /(!\[[^\]]*\]\([^)]*\))(\{:?[^}]*\})?/g;
    const CERCA = /^\s{0,3}(`{3,}|~{3,})/;
    const TAMANHOS = ['pequena', 'media', 'grande'];

    function esc(valor) {
        return String(valor)
            .replace(/&/g, '&amp;').replace(/"/g, '&quot;')
            .replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function atributos(lista) {
        const classes = [];
        const outros = [];
        const re = /([.#])([\w-]+)|([\w-]+)=("([^"]*)"|'([^']*)'|(\S+))/g;
        let m;
        while ((m = re.exec(lista)) !== null) {
            if (m[1] === '.') classes.push(m[2]);
            else if (m[1] === '#') outros.push(`id="${esc(m[2])}"`);
            else {
                const nome = m[3].toLowerCase();
                if (nome.startsWith('on')) continue;          // nada de eventos JavaScript
                const valor = m[5] !== undefined ? m[5] : (m[6] !== undefined ? m[6] : m[7]);
                outros.push(`${nome}="${esc(valor)}"`);
            }
        }
        if (classes.length) outros.unshift(`class="${esc(classes.join(' '))}"`);
        return outros.join(' ');
    }

    function preparar(texto) {
        let emCodigo = false;
        let cerca = '';
        return (texto || '').split('\n').map((linha) => {
            const m = linha.match(CERCA);
            if (m) {
                if (!emCodigo) { emCodigo = true; cerca = m[1][0]; }
                else if (m[1][0] === cerca) { emCodigo = false; }
                return linha;
            }
            if (emCodigo) return linha;
            return linha.replace(IMG_COM_ATRIBUTOS, (_, alt, src, titulo, lista) => {
                const tituloHtml = titulo ? ` title="${esc(titulo)}"` : '';
                const extra = atributos(lista);
                return `<img src="${esc(src)}" alt="${esc(alt)}"${tituloHtml}${extra ? ' ' + extra : ''}>`;
            });
        }).join('\n');
    }

    // Aplica (ou remove, com tamanho vazio) a classe de tamanho nas imagens do trecho
    function aplicarTamanho(trecho, tamanho) {
        let alteradas = 0;
        const novo = trecho.replace(IMG_MARKDOWN, (_, imagem, attrs) => {
            alteradas += 1;
            let resto = '';
            if (attrs) {
                // mantém outros atributos e remove os tamanhos antigos
                resto = attrs.replace(/^\{:?\s*|\s*\}$/g, '')
                    .split(/\s+/).filter((t) => t && !TAMANHOS.includes(t.replace(/^\./, ''))).join(' ');
            }
            const partes = [tamanho ? '.' + tamanho : '', resto].filter(Boolean).join(' ');
            return partes ? `${imagem}{: ${partes} }` : imagem;
        });
        return { novo, alteradas };
    }

    function ligarBotoes(textarea, painel, aoMudar) {
        if (!textarea || !painel) return;
        const aviso = painel.querySelector('.tam-aviso');
        let tempo;
        function avisar(msg) {
            if (!aviso) return;
            aviso.textContent = msg;
            clearTimeout(tempo);
            tempo = setTimeout(() => { aviso.textContent = ''; }, 3500);
        }
        painel.querySelectorAll('[data-tamanho]').forEach((botao) => {
            // mousedown não tira o foco (nem a seleção) do campo de texto
            botao.addEventListener('mousedown', (e) => e.preventDefault());
            botao.addEventListener('click', () => {
                const valor = textarea.value;
                const ini = valor.lastIndexOf('\n', textarea.selectionStart - 1) + 1;
                let fim = valor.indexOf('\n', textarea.selectionEnd);
                if (fim === -1) fim = valor.length;
                const { novo, alteradas } = aplicarTamanho(valor.slice(ini, fim), botao.dataset.tamanho);
                if (!alteradas) {
                    avisar('Coloque o cursor na linha de uma imagem ![...](...).');
                    textarea.focus();
                    return;
                }
                textarea.focus();
                textarea.setSelectionRange(ini, fim);
                // execCommand mantém o Ctrl+Z do navegador; se falhar, troca direto
                if (!document.execCommand || !document.execCommand('insertText', false, novo)) {
                    textarea.value = valor.slice(0, ini) + novo + valor.slice(fim);
                }
                textarea.setSelectionRange(ini, ini + novo.length);
                const nome = botao.textContent.trim();
                avisar(alteradas > 1 ? `${alteradas} imagens: ${nome}.` : `Imagem: ${nome}.`);
                if (aoMudar) aoMudar();
            });
        });
    }

    window.DWImagens = { preparar, ligarBotoes, aplicarTamanho };
})();
