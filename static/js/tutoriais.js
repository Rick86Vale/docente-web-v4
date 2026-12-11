// Chave liberar/ocultar tutorial: envia sem recarregar e atualiza o selo na hora.
// Sem JavaScript, o formulário funciona normalmente (POST + redirecionamento).
document.addEventListener('submit', async (e) => {
    const form = e.target.closest('.tl-form');
    if (!form) return;
    e.preventDefault();
    const botao = form.querySelector('.tl-chave');
    botao.disabled = true;
    try {
        const r = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Requested-With': 'fetch' } });
        if (!r.ok) throw new Error(r.status);
        const d = await r.json();
        const selo = form.querySelector('.tl-selo');
        selo.classList.toggle('on', d.liberado);
        selo.classList.toggle('off', !d.liberado);
        selo.querySelector('i').className = 'fas ' + (d.liberado ? 'fa-eye' : 'fa-lock');
        selo.querySelector('.tl-texto').textContent = d.liberado ? 'Liberado para alunos' : 'Rascunho · somente professor';
        botao.setAttribute('aria-checked', d.liberado ? 'true' : 'false');
        botao.title = d.liberado ? 'Ocultar dos alunos' : 'Liberar para os alunos das suas turmas';
        form.dataset.liberado = d.liberado ? '1' : '0';
        const card = form.closest('.tut-row'); if (card) card.classList.toggle('rascunho', !d.liberado);
        const cont = document.getElementById('cont-liberados');
        if (cont) cont.textContent = document.querySelectorAll('.tl-form[data-liberado="1"]').length;
    } catch (_) {
        form.submit();   // falhou o fetch: envia do jeito tradicional
        return;
    }
    botao.disabled = false;
});
