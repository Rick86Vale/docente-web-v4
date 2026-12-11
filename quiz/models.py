# Path: quiz/models.py
"""Quiz ao vivo: partidas gamificadas com as questões do banco (app questoes).

As questões NÃO são copiadas: ItemPartida só aponta para questoes.Questao, como os
Questionários Assíncronos fazem com QuestaoQuestionario.
"""
import uuid

from django.conf import settings
from django.db import models


# ---------------------------------------------------------------------------
# Regra de pontuação (calculada só no servidor)
#   errou ou tempo esgotado ............ 0
#   acertou ............................ PONTOS_ACERTO + bônus de rapidez
#   bônus de rapidez ................... BONUS_MAXIMO × (1 − t / T), mínimo 0
#       t = tempo entre o servidor entregar a questão ao aluno e receber a resposta
#       T = tempo limite da questão; sem limite, T = TEMPO_REFERENCIA_SEM_LIMITE
# ---------------------------------------------------------------------------
PONTOS_ACERTO = 500
BONUS_MAXIMO = 500
TEMPO_REFERENCIA_SEM_LIMITE = 30   # segundos
TOLERANCIA_REDE = 2                # segundos aceitos além do limite (latência)


def calcular_pontos(correta, tempo_ms, limite_segundos):
    if not correta:
        return 0
    referencia = (limite_segundos or TEMPO_REFERENCIA_SEM_LIMITE) * 1000
    fracao = max(0.0, 1 - (tempo_ms or 0) / referencia)
    return PONTOS_ACERTO + round(BONUS_MAXIMO * fracao)


class PartidaQuiz(models.Model):
    AGUARDANDO = 'AGUARDANDO'
    EM_ANDAMENTO = 'EM_ANDAMENTO'
    ENCERRADA = 'ENCERRADA'
    ESTADOS = [
        (AGUARDANDO, 'Aguardando liberação'),
        (EM_ANDAMENTO, 'Em andamento'),
        (ENCERRADA, 'Encerrada'),
    ]
    MOTIVOS = [
        ('PROFESSOR', 'Encerrada pelo professor'),
        ('TODOS', 'Todos os alunos das turmas terminaram'),
    ]

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    titulo = models.CharField(max_length=200)
    criador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='partidas_quiz')
    disciplina = models.ForeignKey('academico.Disciplina', on_delete=models.SET_NULL, null=True, blank=True,
                                   help_text="Vazia quando as questões são de várias disciplinas.")
    turmas = models.ManyToManyField('academico.Turma', related_name='partidas_quiz', blank=True)
    questoes = models.ManyToManyField('questoes.Questao', through='ItemPartida', related_name='partidas_quiz')
    tempo_por_questao = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="Tempo por questão (segundos)",
        help_text="Vazio = sem limite de tempo.")
    estado = models.CharField(max_length=20, choices=ESTADOS, default=AGUARDANDO)
    motivo_encerramento = models.CharField(max_length=20, choices=MOTIVOS, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)
    iniciada_em = models.DateTimeField(null=True, blank=True)
    encerrada_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-criada_em']
        verbose_name = "Partida de quiz ao vivo"
        verbose_name_plural = "Partidas de quiz ao vivo"

    def __str__(self):
        return self.titulo

    @property
    def total_questoes(self):
        return self.itens.count()


class ItemPartida(models.Model):
    partida = models.ForeignKey(PartidaQuiz, on_delete=models.CASCADE, related_name='itens')
    questao = models.ForeignKey('questoes.Questao', on_delete=models.CASCADE)
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ordem', 'id']
        constraints = [models.UniqueConstraint(fields=['partida', 'questao'], name='quiz_item_unico')]

    def __str__(self):
        return f"{self.partida} · {self.ordem + 1}"


class Participacao(models.Model):
    partida = models.ForeignKey(PartidaQuiz, on_delete=models.CASCADE, related_name='participacoes')
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='participacoes_quiz')
    entrou_em = models.DateTimeField(auto_now_add=True)
    pontos = models.PositiveIntegerField(default=0)
    acertos = models.PositiveIntegerField(default=0)
    respondidas = models.PositiveIntegerField(default=0)
    tempo_total_ms = models.PositiveBigIntegerField(default=0, help_text="Desempate: soma do tempo das respostas.")
    concluiu_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['partida', 'aluno'], name='quiz_participacao_unica')]

    def __str__(self):
        return f"{self.aluno} · {self.partida}"


class RespostaQuiz(models.Model):
    """Criada quando o servidor ENTREGA a questão ao aluno (exibida_em) e completada na resposta.
    Uma por aluno e questão: não há como responder duas vezes."""
    participacao = models.ForeignKey(Participacao, on_delete=models.CASCADE, related_name='respostas')
    item = models.ForeignKey(ItemPartida, on_delete=models.CASCADE, related_name='respostas')
    alternativa = models.ForeignKey('questoes.Alternativa', on_delete=models.SET_NULL, null=True, blank=True)
    exibida_em = models.DateTimeField()
    respondida_em = models.DateTimeField(null=True, blank=True)
    tempo_ms = models.PositiveIntegerField(null=True, blank=True)
    correta = models.BooleanField(default=False)
    esgotou_tempo = models.BooleanField(default=False)
    pontos = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['participacao', 'item'], name='quiz_resposta_unica')]
