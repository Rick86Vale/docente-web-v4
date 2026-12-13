# provas/models.py
"""Provas elaboradas a partir do banco de questões, com versões (ramificações).

Prova (matriz) -> VersaoProva (V1, V2, ...) -> ItemVersao (questão na posição N da versão).
Código da matriz: P + ano (2) + mês (2) + 4 alfanuméricos (P26128K2M); cada versão
acrescenta "-" + número com 2 dígitos (P26128K2M-01). Cada item guarda a ordem das alternativas e a letra correta no momento da
geração, para o gabarito continuar confiável mesmo que a questão seja editada depois.
"""
import random
import string
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def gerar_codigo_prova(modelo=None):
    """P + ano (2 dígitos) + mês (2 dígitos) + 4 caracteres A-Z/0-9, único. Ex.: P26128K2M."""
    modelo = modelo or Prova
    hoje = timezone.localdate()
    prefixo = f"P{hoje:%y%m}"
    while True:
        codigo = prefixo + ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
        if not modelo.objects.filter(codigo=codigo).exists():
            return codigo


def codigo_versao(codigo_prova, numero):
    return f"{codigo_prova}-{numero:02d}"


class Prova(models.Model):
    MODO_ORDEM = 'ordem'
    MODO_QUESTOES = 'questoes'
    MODOS_VARIACAO = [
        (MODO_ORDEM, 'Mesmas questões, mudando a ordem'),
        (MODO_QUESTOES, 'Questões diferentes entre as versões'),
    ]
    QTD_EXATA = 'exata'
    QTD_BASE = 'base'
    MODOS_QUANTIDADE = [
        (QTD_EXATA, 'Número exato de questões'),
        (QTD_BASE, 'Base comum com questões diferentes por versão'),
    ]

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    codigo = models.CharField(max_length=20, unique=True, editable=False, verbose_name="Código")
    titulo = models.CharField(max_length=200, verbose_name="Título")
    instrucoes = models.TextField(blank=True, verbose_name="Instruções para o aluno")
    # Cabeçalho impresso em todas as versões
    instituicao = models.CharField(max_length=200, blank=True, verbose_name="Instituição")
    curso = models.CharField(max_length=200, blank=True, verbose_name="Curso")
    disciplina_cabecalho = models.CharField(max_length=200, blank=True, verbose_name="Disciplina (cabeçalho)")
    professor_nome = models.CharField(max_length=200, blank=True, verbose_name="Professor(a)")
    criador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='provas')
    disciplinas = models.ManyToManyField('academico.Disciplina', related_name='provas', verbose_name="Disciplinas")
    # Banco de questões escolhido pelo professor (de onde saem as versões e as trocas)
    questoes = models.ManyToManyField('questoes.Questao', related_name='provas_banco', blank=True)

    modo_quantidade = models.CharField(max_length=10, choices=MODOS_QUANTIDADE, default=QTD_EXATA)
    total_questoes = models.PositiveSmallIntegerField(verbose_name="Questões por versão")
    questoes_diferentes = models.PositiveSmallIntegerField(
        default=0, verbose_name="Questões diferentes por versão",
        help_text="Só no modo 'questões diferentes': quantas questões de cada versão não aparecem nas outras.")
    num_versoes = models.PositiveSmallIntegerField(default=1, verbose_name="Número de versões")
    modo_variacao = models.CharField(max_length=10, choices=MODOS_VARIACAO, default=MODO_ORDEM)
    embaralhar_questoes = models.BooleanField(default=True, verbose_name="Embaralhar a ordem das questões")
    embaralhar_alternativas = models.BooleanField(default=True, verbose_name="Embaralhar as alternativas")
    semente = models.PositiveBigIntegerField(default=0, editable=False,
                                             help_text="Semente da geração: a mesma semente reproduz as mesmas versões.")
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-criada_em']
        verbose_name = 'Prova'
        verbose_name_plural = 'Provas'

    def __str__(self):
        return f"{self.codigo} — {self.titulo}"

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = gerar_codigo_prova()
        super().save(*args, **kwargs)

    @property
    def diferentes_efetivo(self):
        """Quantas questões de cada versão são exclusivas dela."""
        if self.modo_variacao == self.MODO_ORDEM or self.num_versoes < 2:
            return 0
        return self.total_questoes if self.modo_quantidade == self.QTD_EXATA else self.questoes_diferentes

    @property
    def base_comum(self):
        return self.total_questoes - self.diferentes_efetivo

    @property
    def questoes_necessarias(self):
        return necessarias(self.total_questoes, self.diferentes_efetivo, self.num_versoes)


def necessarias(total, diferentes, versoes):
    """Questões distintas que o banco precisa ter: base comum + exclusivas de cada versão."""
    return (total - diferentes) + diferentes * max(1, versoes)


class VersaoProva(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    prova = models.ForeignKey(Prova, on_delete=models.CASCADE, related_name='versoes')
    numero = models.PositiveSmallIntegerField()
    codigo = models.CharField(max_length=30, unique=True, editable=False,
                              help_text="Derivado do código da prova: P26128K2M-01, -02, ...")
    semente = models.PositiveBigIntegerField(default=0, editable=False)

    class Meta:
        ordering = ['prova', 'numero']
        unique_together = ('prova', 'numero')
        verbose_name = 'Versão da prova'
        verbose_name_plural = 'Versões da prova'

    def __str__(self):
        return self.codigo

    def save(self, *args, **kwargs):
        self.codigo = codigo_versao(self.prova.codigo, self.numero)
        super().save(*args, **kwargs)


class ItemVersao(models.Model):
    versao = models.ForeignKey(VersaoProva, on_delete=models.CASCADE, related_name='itens')
    posicao = models.PositiveSmallIntegerField()
    # Questão apagada do banco: o item fica (com o identificador guardado) para não quebrar a prova
    questao = models.ForeignKey('questoes.Questao', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    identificador_questao = models.CharField(max_length=20, blank=True)
    comum = models.BooleanField(default=True, help_text="Faz parte da base comum a todas as versões.")
    ordem_alternativas = models.JSONField(default=list, blank=True,
                                          help_text="IDs das alternativas na ordem desta versão.")
    letra_correta = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ['versao', 'posicao']
        unique_together = ('versao', 'posicao')
