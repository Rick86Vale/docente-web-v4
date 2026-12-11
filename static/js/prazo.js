// Path: static/js/prazo.js
// Atualiza ao vivo a cor e o texto do prazo dos questionários (regra de static/css/prazo.css).
// Cada cartão: <div class="qz" data-prazo-inicio="ISO" data-prazo-fim="ISO" data-prazo-base="ISO">
//   com [data-prazo-texto] (etiqueta) e [data-prazo-barra] (barra) dentro.
// data-prazo-base = início usado para a metade quando não há data de abertura (criação do questionário).
// A hora do servidor vem em data-agora (segundos) na própria tag <script>, para não depender do relógio do aluno.
(function () {
    const script = document.currentScript;
    const desvio = script && script.dataset.agora ? script.dataset.agora * 1000 - Date.now() : 0;
    const recarregar = script && script.dataset.recarregar === '1';   // recarrega quando abre/fecha (lista do aluno)
    const agora = () => Date.now() + desvio;
    const data = v => (v ? new Date(v).getTime() : null);

    function duracao(ms) {
        const s = Math.max(0, Math.floor(ms / 1000));
        const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60), seg = s % 60;
        const p = n => String(n).padStart(2, '0');
        if (d) return `${d}d ${h}h`;
        if (h) return `${h}h ${p(m)}min`;
        return `${p(m)}:${p(seg)}`;
    }

    // Mesma regra de _status_do_prazo (questoes/views.py)
    function estado(ini, fim, base, t) {
        if (fim && t > fim) return { cor: 'vermelho', texto: 'Encerrado', progresso: 100, fase: 'encerrado' };
        if (ini && t < ini) return { cor: 'neutro', texto: `Abre em ${duracao(ini - t)}`, progresso: 0, fase: 'antes' };
        if (!fim) return ini ? { cor: 'verde', texto: 'Aberto (sem data de fechamento)', progresso: 0, fase: 'aberto' }
                             : { cor: 'neutro', texto: 'Prazo não configurado', progresso: 0, fase: 'aberto' };
        const comeco = ini || base || t;
        const total = fim - comeco;
        const progresso = total > 0 ? Math.max(0, Math.min(100, (t - comeco) / total * 100)) : 100;
        const resta = `fecha em ${duracao(fim - t)}`;
        return progresso >= 50
            ? { cor: 'amarelo', texto: `Mais da metade do prazo · ${resta}`, progresso, fase: 'aberto' }
            : { cor: 'verde', texto: `No prazo · ${resta}`, progresso, fase: 'aberto' };
    }

    const cartoes = Array.from(document.querySelectorAll('[data-prazo-fim], [data-prazo-inicio]'));
    const fases = new Map();

    function atualizar() {
        const t = agora();
        let mudouFase = false;
        cartoes.forEach(el => {
            const e = estado(data(el.dataset.prazoInicio), data(el.dataset.prazoFim), data(el.dataset.prazoBase), t);
            el.classList.remove('verde', 'amarelo', 'vermelho', 'neutro');
            el.classList.add(e.cor);
            const texto = el.querySelector('[data-prazo-texto]');
            if (texto) texto.textContent = e.texto;
            const barra = el.querySelector('[data-prazo-barra]');
            if (barra) { barra.style.width = e.progresso.toFixed(1) + '%'; barra.parentElement.title = Math.round(e.progresso) + '% do prazo já passou'; }
            if (fases.has(el) && fases.get(el) !== e.fase) mudouFase = true;
            fases.set(el, e.fase);
        });
        if (mudouFase && recarregar) { location.reload(); return; }
        setTimeout(atualizar, 1000);
    }
    if (cartoes.length) atualizar();
})();
