# Path: registro_notas/models.py
"""Registro de Notas: um diário de notas por disciplina + turma, dividido em períodos
(regime mensal, bimestral ou trimestral).

- Atividades manuais: o professor dá o nome, escolhe o período e digita as notas.
- Atividades automáticas: questionários assíncronos e partidas do quiz ao vivo da mesma
  disciplina/turma viram atividades sozinhas, com as notas dos alunos (ver sincronizacao.py).
- Médias: calculadas na hora (ver calculo.py), nunca gravadas, para não ficarem desatualizadas.
"""
import uuid

from django.conf import settings
from django.db import models


class RegistroNotas(models.Model):
    MENSAL = 'MENSAL'
    BIMESTRAL = 'BIMESTRAL'
    TRIMESTRAL = 'TRIMESTRAL'
    REGIMES = [(MENSAL, 'Mensal'), (BIMESTRAL, 'Bimestral'), (TRIMESTRAL, 'Trimestral')]
    # Nome de cada período e quantidade sugerida ao escolher o regime
    NOME_PERIODO = {MENSAL: 'Mês', BIMESTRAL: 'Bimestre', TRIMESTRAL: 'Trimestre'}
    QUANTIDADE_SUGERIDA = {MENSAL: 10, BIMESTRAL: 4, TRIMESTRAL: 3}
    MAX_PERIODOS = 12

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    professor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='registros_notas')
    disciplina = models.ForeignKey('academico.Disciplina', on_delete=models.CASCADE, related_name='registros_notas')
    turma = models.ForeignKey('academico.Turma', on_delete=models.CASCADE, related_name='registros_notas')
    regime = models.CharField(max_length=12, choices=REGIMES, default=BIMESTRAL, verbose_name="Regime letivo")
    escala = models.DecimalField(max_digits=6, decimal_places=2, default=10, verbose_name="Escala das médias",
                                 help_text="Nota máxima das médias (ex.: 10 ou 100).")
    # A nota de prova SEMPRE conta na média. Aqui só se escolhe COMO ela entra.
    PROVA_JUNTO = 'JUNTO'
    PROVA_PERCENTUAL = 'PERCENTUAL'
    CALCULOS_PROVA = [
        (PROVA_JUNTO, 'Junto com as atividades (pelo peso de cada uma)'),
        (PROVA_PERCENTUAL, 'Com peso fixo na média do período (%)'),
    ]
    calculo_prova = models.CharField(
        max_length=12, choices=CALCULOS_PROVA, default=PROVA_JUNTO, verbose_name="Como a prova entra na média",
        help_text="Junto: a prova é mais uma nota na média, com o peso dela. Peso fixo: ex. 40% prova + 60% atividades.")
    peso_prova = models.PositiveSmallIntegerField(default=50, verbose_name="Peso das provas (%)",
                                                  help_text="Parte da média do período que vem das provas.")
    ausente_conta_zero = models.BooleanField(
        default=True, verbose_name="Nota em branco conta como zero",
        help_text="Só depois que a atividade fecha (questionário encerrado ou atividade com notas lançadas).")
    importar_questionarios = models.BooleanField(default=True, verbose_name="Trazer notas dos questionários assíncronos")
    importar_quiz = models.BooleanField(default=True, verbose_name="Trazer notas do quiz ao vivo")
    automaticas_entram_na_media = models.BooleanField(
        default=True, verbose_name="Novos questionários e quiz já entram na média",
        help_text="Desligado: aparecem no registro com as notas, mas fora da média, até você marcar quais contam.")
    visivel_aluno = models.BooleanField(default=True, verbose_name="Alunos podem ver as próprias notas")
    periodo_atual = models.ForeignKey('Periodo', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                      verbose_name="Período em andamento",
                                      help_text="Recebe as notas automáticas quando os períodos não têm datas.")
    criado_em = models.DateTimeField(auto_now_add=True)

    @property
    def prova_percentual(self):
        return self.calculo_prova == self.PROVA_PERCENTUAL

    class Meta:
        verbose_name = "Registro de notas"
        verbose_name_plural = "Registros de notas"
        ordering = ['disciplina__nome', 'turma__nome']
        constraints = [models.UniqueConstraint(fields=['disciplina', 'turma'], name='registro_notas_unico')]

    def __str__(self):
        return f"{self.disciplina} · {self.turma.nome}"

    @property
    def estilo_css(self):
        """Variáveis CSS com as cores da disciplina (topo, abas, colunas de média)."""
        from academico.impressao_visual import paleta
        p = paleta(self.disciplina)
        return f"--rn-grad: {p['gradiente']}; --rn-cor: {p['acento']}; --rn-claro: {p['claro']};"

    def nome_padrao(self, ordem, regime=None):
        return f"{ordem}º {self.NOME_PERIODO[regime or self.regime]}"

    def ajustar_periodos(self, quantidade, regime_anterior=None):
        """Cria/remove períodos até ficar com `quantidade`. Períodos removidos passam suas
        atividades para o último que sobra. Renomeia os que ainda têm o nome padrão do regime anterior."""
        quantidade = max(1, min(int(quantidade), self.MAX_PERIODOS))
        periodos = list(self.periodos.order_by('ordem'))
        if regime_anterior and regime_anterior != self.regime:
            for p in periodos:
                if p.nome == self.nome_padrao(p.ordem, regime_anterior):
                    p.nome = self.nome_padrao(p.ordem)
                    p.save(update_fields=['nome'])
        for ordem in range(len(periodos) + 1, quantidade + 1):
            periodos.append(Periodo.objects.create(registro=self, ordem=ordem, nome=self.nome_padrao(ordem)))
        if len(periodos) > quantidade:
            ultimo = periodos[quantidade - 1]
            sobra = [p.pk for p in periodos[quantidade:]]
            self.atividades.filter(periodo_id__in=sobra).update(periodo=ultimo)
            if self.periodo_atual_id in sobra:
                self.periodo_atual = ultimo
                self.save(update_fields=['periodo_atual'])
            Periodo.objects.filter(pk__in=sobra).delete()
        if not self.periodo_atual_id:
            self.periodo_atual = self.periodos.order_by('ordem').first()
            self.save(update_fields=['periodo_atual'])


class Periodo(models.Model):
    registro = models.ForeignKey(RegistroNotas, on_delete=models.CASCADE, related_name='periodos')
    ordem = models.PositiveSmallIntegerField()
    nome = models.CharField(max_length=60)
    data_inicio = models.DateField(null=True, blank=True, verbose_name="Início")
    data_fim = models.DateField(null=True, blank=True, verbose_name="Fim")
    # "Enviar notas": fecha o período (nada mais é lançado nem alterado, nem as notas automáticas).
    # Reaberto pelo "Ajuste de notas", que pede a senha do professor.
    notas_enviadas_em = models.DateTimeField(null=True, blank=True, verbose_name="Notas enviadas em")

    class Meta:
        ordering = ['ordem']
        constraints = [models.UniqueConstraint(fields=['registro', 'ordem'], name='periodo_ordem_unica')]

    def __str__(self):
        return self.nome

    def contem(self, data):
        return bool(self.data_inicio and self.data_fim and self.data_inicio <= data <= self.data_fim)

    @property
    def enviado(self):
        return self.notas_enviadas_em is not None


class Atividade(models.Model):
    ATIVIDADE = 'ATIVIDADE'
    PROVA = 'PROVA'
    TIPOS = [(ATIVIDADE, 'Atividade / trabalho'), (PROVA, 'Prova')]
    MANUAL = 'MANUAL'
    QUESTIONARIO = 'QUESTIONARIO'
    QUIZ = 'QUIZ'
    ORIGENS = [(MANUAL, 'Lançada pelo professor'), (QUESTIONARIO, 'Questionário assíncrono'), (QUIZ, 'Quiz ao vivo')]

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    registro = models.ForeignKey(RegistroNotas, on_delete=models.CASCADE, related_name='atividades')
    periodo = models.ForeignKey(Periodo, on_delete=models.CASCADE, related_name='atividades', verbose_name="Período")
    titulo = models.CharField(max_length=150, verbose_name="Nome da atividade")
    tipo = models.CharField(max_length=10, choices=TIPOS, default=ATIVIDADE)
    origem = models.CharField(max_length=12, choices=ORIGENS, default=MANUAL, editable=False)
    questionario = models.ForeignKey('questoes.Questionario', on_delete=models.CASCADE, null=True, blank=True,
                                     related_name='atividades_registro', editable=False)
    partida = models.ForeignKey('quiz.PartidaQuiz', on_delete=models.CASCADE, null=True, blank=True,
                                related_name='atividades_registro', editable=False)
    nota_maxima = models.DecimalField(max_digits=6, decimal_places=2, default=10, verbose_name="Vale (nota máxima)")
    peso = models.DecimalField(max_digits=5, decimal_places=2, default=1, verbose_name="Peso")
    contabilizar = models.BooleanField(default=True, verbose_name="Entra na média")
    data = models.DateField(null=True, blank=True, verbose_name="Data")
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['periodo__ordem', 'tipo', 'data', 'criada_em', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['registro', 'questionario'], condition=models.Q(questionario__isnull=False),
                                    name='atividade_questionario_unica'),
            models.UniqueConstraint(fields=['registro', 'partida'], condition=models.Q(partida__isnull=False),
                                    name='atividade_partida_unica'),
        ]

    def __str__(self):
        return self.titulo

    @property
    def automatica(self):
        return self.origem != self.MANUAL

    @property
    def e_prova(self):
        return self.tipo == self.PROVA


class Nota(models.Model):
    atividade = models.ForeignKey(Atividade, on_delete=models.CASCADE, related_name='notas')
    aluno = models.ForeignKey('academico.Aluno', on_delete=models.CASCADE, related_name='notas_registro')
    valor = models.DecimalField(max_digits=6, decimal_places=2)
    automatica = models.BooleanField(default=False, editable=False)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['atividade', 'aluno'], name='nota_unica_por_aluno')]

    def __str__(self):
        return f"{self.aluno} · {self.atividade}: {self.valor}"
