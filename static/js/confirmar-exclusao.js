/* Botões com data-confirmar-exclusao="<nome>": aviso antes de abrir a tela de exclusão (que ainda pede a senha). */
document.addEventListener('click', function (e) {
    var botao = e.target.closest('[data-confirmar-exclusao]');
    if (!botao) return;
    var nome = botao.getAttribute('data-confirmar-exclusao');
    if (!window.confirm('Excluir a turma “' + nome + '”?\n\nOs avisos e eventos da turma serão apagados e os alunos deixarão de estar matriculados nela. ' +
                        'Esta ação não pode ser desfeita.\n\nNa próxima tela você confirma com a sua senha.')) {
        e.preventDefault();
    }
});
