/* Botões [data-copiar="id-do-elemento"]: copiam o texto do elemento (Minhas turmas, Editar e Detalhes da turma). */
// Botões "Copiar": usa a área de transferência; sem ela (http fora do localhost), seleciona o texto
document.querySelectorAll('[data-copiar]').forEach(botao => {
    botao.addEventListener('click', async () => {
        const alvo = document.getElementById(botao.dataset.copiar);
        const texto = alvo.textContent.trim();
        const rotulo = botao.querySelector('span');
        let ok = false;
        // A API pode ficar sem responder (sem foco/permissão): após 1 s, usa a cópia alternativa
        const limite = new Promise((_, falha) => setTimeout(() => falha(new Error('tempo')), 1000));
        try { await Promise.race([navigator.clipboard.writeText(texto), limite]); ok = true; } catch (e) {
            const area = document.createElement('textarea');
            area.value = texto; area.setAttribute('readonly', ''); area.style.position = 'fixed'; area.style.opacity = '0';
            document.body.appendChild(area); area.select();
            try { ok = document.execCommand('copy'); } catch (e2) {}
            area.remove();
        }
        if (!ok) {   // último recurso: deixa o texto selecionado para Ctrl/Cmd+C
            const sel = window.getSelection(), r = document.createRange();
            r.selectNodeContents(alvo); sel.removeAllRanges(); sel.addRange(r);
        }
        botao.classList.toggle('copiado', ok);
        rotulo.textContent = ok ? 'Copiado!' : 'Selecionado';
        botao.querySelector('i').className = 'fas ' + (ok ? 'fa-check' : 'fa-i-cursor');
        clearTimeout(botao._t);
        botao._t = setTimeout(() => { botao.classList.remove('copiado'); rotulo.textContent = 'Copiar'; botao.querySelector('i').className = 'fas fa-copy'; }, 2000);
    });
});
