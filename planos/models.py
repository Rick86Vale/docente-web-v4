# Path: planos/models.py
"""Planos de aula do professor: estrutura pedagógica, calendário, BNCC, biblioteca e compartilhamento.

- PlanoAula: identificação (disciplina, turma, ano/série, data, duração), BNCC, objetivos, roteiro
  (EtapaPlano), recursos (RecursoPlano), avaliação e observações pós-aula.
- HorarioAula / DiaSemAula: dias e horários de aula de cada turma e os dias sem aula (feriados,
  eventos) — base do calendário e do planejamento da semana/bimestre.
- Periodo: um planejamento de semana ou bimestre (vários planos criados de uma vez).
- HabilidadeBNCC: lista inicial do sistema (professor vazio) + códigos próprios do professor.
"""
import secrets
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

User = settings.AUTH_USER_MODEL

DIAS_SEMANA = [(0, 'Segunda'), (1, 'Terça'), (2, 'Quarta'), (3, 'Quinta'), (4, 'Sexta'), (5, 'Sábado'), (6, 'Domingo')]
DIAS_CURTOS = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']


class HabilidadeBNCC(models.Model):
    TIPOS = [('HABILIDADE', 'Habilidade'), ('COMPETENCIA', 'Competência geral')]
    ETAPAS = [('EI', 'Educação Infantil'), ('EF', 'Ensino Fundamental'), ('EM', 'Ensino Médio')]

    codigo = models.CharField('Código', max_length=30)
    descricao = models.TextField('Descrição')
    tipo = models.CharField(max_length=12, choices=TIPOS, default='HABILIDADE')
    etapa = models.CharField(max_length=2, choices=ETAPAS, blank=True)
    componente = models.CharField('Componente / área', max_length=80, blank=True)
    anos = models.CharField('Ano(s)', max_length=40, blank=True, help_text='Ex.: 6º ano, 1ª a 3ª série')
    professor = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='habilidades_bncc',
                                  help_text='Vazio = lista do sistema; preenchido = código cadastrado pelo professor')
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['tipo', 'codigo']
        verbose_name = 'Habilidade/competência BNCC'
        verbose_name_plural = 'Habilidades e competências BNCC'
        constraints = [
            models.UniqueConstraint(fields=['codigo', 'professor'], name='bncc_codigo_por_professor'),
            models.UniqueConstraint(fields=['codigo'], condition=Q(professor__isnull=True), name='bncc_codigo_sistema'),
        ]

    def __str__(self):
        return f'{self.codigo} – {self.descricao[:80]}'

    @classmethod
    def visiveis(cls, user):
        """Lista do sistema + códigos do professor; a versão do professor substitui a do sistema de mesmo código."""
        proprios = cls.objects.filter(professor=user).values('codigo')
        return cls.objects.filter(Q(professor=user) | (Q(professor__isnull=True) & ~Q(codigo__in=proprios)))


class HorarioAula(models.Model):
    """Dia da semana e horário de aula de uma disciplina numa turma."""
    professor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='horarios_aula')
    turma = models.ForeignKey('academico.Turma', on_delete=models.CASCADE, related_name='horarios_aula')
    disciplina = models.ForeignKey('academico.Disciplina', on_delete=models.CASCADE, related_name='horarios_aula')
    dia_semana = models.PositiveSmallIntegerField('Dia da semana', choices=DIAS_SEMANA)
    hora_inicio = models.TimeField('Início', null=True, blank=True)
    aulas = models.PositiveSmallIntegerField('Aulas seguidas', default=1)
    duracao_min = models.PositiveSmallIntegerField('Minutos por aula', default=50)

    class Meta:
        ordering = ['dia_semana', 'hora_inicio']
        verbose_name = 'Horário de aula'
        verbose_name_plural = 'Horários de aula'
        constraints = [models.UniqueConstraint(fields=['turma', 'disciplina', 'dia_semana', 'hora_inicio'],
                                               name='horario_unico_por_turma')]

    def __str__(self):
        hora = f' {self.hora_inicio:%H:%M}' if self.hora_inicio else ''
        return f'{DIAS_CURTOS[self.dia_semana]}{hora} · {self.aulas}×{self.duracao_min} min'


class DiaSemAula(models.Model):
    """Feriado, evento ou imprevisto: não há aula nesta data (numa turma ou em todas)."""
    professor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='dias_sem_aula')
    data = models.DateField()
    motivo = models.CharField(max_length=120, blank=True)
    turma = models.ForeignKey('academico.Turma', on_delete=models.CASCADE, null=True, blank=True,
                              help_text='Vazio = todas as turmas')

    class Meta:
        ordering = ['data']
        verbose_name = 'Dia sem aula'
        verbose_name_plural = 'Dias sem aula'

    def __str__(self):
        return f'{self.data:%d/%m/%Y} {self.motivo}'.strip()


class Periodo(models.Model):
    """Planejamento de uma semana, de um bimestre/período ou de uma aula avulsa."""
    TIPOS = [('AULA', 'Aula avulsa'), ('SEMANA', 'Semana'), ('BIMESTRE', 'Bimestre / período')]

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    professor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='periodos_planejamento')
    disciplina = models.ForeignKey('academico.Disciplina', on_delete=models.CASCADE, related_name='periodos_planejamento')
    turma = models.ForeignKey('academico.Turma', on_delete=models.SET_NULL, null=True, blank=True)
    tipo = models.CharField(max_length=10, choices=TIPOS, default='SEMANA')
    titulo = models.CharField('Título', max_length=200, blank=True)
    inicio = models.DateField()
    fim = models.DateField()
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-inicio']
        verbose_name = 'Período de planejamento'
        verbose_name_plural = 'Períodos de planejamento'

    def __str__(self):
        return self.titulo or f'{self.get_tipo_display()} {self.inicio:%d/%m}–{self.fim:%d/%m}'


class PlanoAula(models.Model):
    METODOLOGIAS = [
        ('EXPOSITIVA', 'Aula expositiva dialogada'),
        ('INVERTIDA', 'Sala de aula invertida'),
        ('PROBLEMAS', 'Aprendizagem baseada em problemas'),
        ('PROJETOS', 'Aprendizagem baseada em projetos'),
        ('ESTACOES', 'Rotação por estações'),
        ('PARES', 'Instrução por pares (peer instruction)'),
        ('GAMIFICACAO', 'Gamificação'),
        ('MAO_NA_MASSA', 'Atividade prática / mão na massa'),
    ]
    SITUACOES = [('RASCUNHO', 'Rascunho'), ('PLANEJADO', 'Planejado'), ('CONCLUIDO', 'Concluído')]

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    professor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='planos_aula')
    disciplina = models.ForeignKey('academico.Disciplina', on_delete=models.CASCADE, related_name='planos_aula')
    turma = models.ForeignKey('academico.Turma', on_delete=models.SET_NULL, null=True, blank=True, related_name='planos_aula')
    periodo = models.ForeignKey(Periodo, on_delete=models.SET_NULL, null=True, blank=True, related_name='planos')
    origem = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='copias',
                               help_text='Plano do qual este foi duplicado')

    # Identificação
    titulo = models.CharField('Tema da aula', max_length=200)
    ano_serie = models.CharField('Ano/série', max_length=40, blank=True)
    data = models.DateField('Data', null=True, blank=True)
    horario = models.TimeField('Horário', null=True, blank=True)
    duracao_min = models.PositiveSmallIntegerField('Minutos por aula', default=50)
    quantidade_aulas = models.PositiveSmallIntegerField('Aulas (blocos)', default=1)

    # Alinhamento curricular e objetivos
    habilidades = models.ManyToManyField(HabilidadeBNCC, blank=True, related_name='planos', verbose_name='Habilidades BNCC')
    objetivos = models.TextField('Objetivos de aprendizagem', blank=True,
                                 help_text='Um por linha: o que o aluno deve compreender, analisar ou conseguir fazer.')

    # Roteiro, metodologia e sugestões
    metodologia = models.CharField('Metodologia', max_length=20, choices=METODOLOGIAS, blank=True)
    atividades_sugeridas = models.TextField('Atividades e exercícios', blank=True)
    topicos_slides = models.TextField('Tópicos dos slides', blank=True)

    # Avaliação
    avaliacao_criterios = models.TextField('Critérios de avaliação', blank=True)
    avaliacao_instrumentos = models.TextField('Instrumentos de avaliação', blank=True)

    # Execução e pós-aula
    situacao = models.CharField('Situação', max_length=10, choices=SITUACOES, default='PLANEJADO')
    concluido_em = models.DateTimeField(null=True, blank=True)
    obs_funcionou = models.TextField('O que funcionou', blank=True)
    obs_duvidas = models.TextField('Dúvidas recorrentes', blank=True)
    obs_ajustes = models.TextField('Ajustes para a próxima turma', blank=True)

    # Compartilhamento por link (somente leitura; revogável)
    token_link = models.CharField(max_length=32, unique=True, null=True, blank=True, editable=False)
    compartilhado_em = models.DateTimeField(null=True, blank=True)

    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['data', 'horario', 'criado_em']
        verbose_name = 'Plano de aula'
        verbose_name_plural = 'Planos de aula'
        indexes = [models.Index(fields=['professor', 'data'])]

    def __str__(self):
        return self.titulo

    @property
    def concluido(self):
        return self.situacao == 'CONCLUIDO'

    @property
    def minutos_total(self):
        return (self.duracao_min or 0) * (self.quantidade_aulas or 1)

    def minutos_etapas(self):
        return sum(e.minutos or 0 for e in self.etapas.all())

    def linhas(self, campo):
        return [l.strip(' -•\t') for l in (getattr(self, campo) or '').splitlines() if l.strip(' -•\t')]

    def gerar_token_link(self):
        """Novo token aleatório (o link anterior deixa de funcionar). Não salva."""
        self.token_link = secrets.token_urlsafe(18)[:24]
        return self.token_link


class EtapaPlano(models.Model):
    TIPOS = [
        ('ACOLHIMENTO', 'Acolhimento / conhecimentos prévios'),
        ('EXPLICACAO', 'Explicação / construção do conceito'),
        ('PRATICA', 'Atividade prática / dinâmica'),
        ('ENCERRAMENTO', 'Encerramento / síntese'),
        ('AVALIACAO', 'Avaliação'),
        ('OUTRA', 'Outra etapa'),
    ]

    plano = models.ForeignKey(PlanoAula, on_delete=models.CASCADE, related_name='etapas')
    ordem = models.PositiveSmallIntegerField(default=0)
    tipo = models.CharField(max_length=14, choices=TIPOS, default='OUTRA')
    titulo = models.CharField('Etapa', max_length=150)
    minutos = models.PositiveSmallIntegerField(default=10)
    descricao = models.TextField('O que acontece', blank=True)
    concluida = models.BooleanField(default=False)

    class Meta:
        ordering = ['ordem', 'pk']
        verbose_name = 'Etapa do plano'
        verbose_name_plural = 'Etapas do plano'

    def __str__(self):
        return f'{self.titulo} ({self.minutos} min)'


class RecursoPlano(models.Model):
    TIPOS = [('SLIDES', 'Slides'), ('VIDEO', 'Vídeo'), ('TEXTO', 'Texto'), ('EXERCICIO', 'Exercícios'),
             ('LINK', 'Link'), ('OUTRO', 'Outro material')]
    ICONES = {'SLIDES': 'fa-display', 'VIDEO': 'fa-circle-play', 'TEXTO': 'fa-file-lines', 'EXERCICIO': 'fa-pen-to-square',
              'LINK': 'fa-link', 'OUTRO': 'fa-box'}

    plano = models.ForeignKey(PlanoAula, on_delete=models.CASCADE, related_name='recursos')
    ordem = models.PositiveSmallIntegerField(default=0)
    tipo = models.CharField(max_length=10, choices=TIPOS, default='OUTRO')
    titulo = models.CharField('Material', max_length=200)
    url = models.URLField('Link', max_length=500, blank=True)
    observacao = models.CharField('Observação', max_length=300, blank=True)

    class Meta:
        ordering = ['ordem', 'pk']
        verbose_name = 'Recurso do plano'
        verbose_name_plural = 'Recursos do plano'

    def __str__(self):
        return self.titulo

    @property
    def icone(self):
        return self.ICONES.get(self.tipo, 'fa-box')
