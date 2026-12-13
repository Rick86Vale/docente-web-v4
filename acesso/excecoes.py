class ConteudoSuspenso(Exception):
    """Aluno tentando abrir conteúdo de um professor impedido há mais de 90 dias.
    O LiberacaoMiddleware transforma isto numa página explicativa (403)."""

    def __init__(self, professor=None, disciplina=None):
        super().__init__('Conteúdo suspenso')
        self.professor = professor
        self.disciplina = disciplina
