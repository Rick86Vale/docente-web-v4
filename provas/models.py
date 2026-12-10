# Path: provas/models.py
import hashlib
import random
import uuid
from django.db import models
from django.conf import settings
from academico.models import Disciplina, Turma
from questoes.models import Questao


# ==========================================
# 1. PROVA MESTRA (CONFIGURAÇÕES E CABEÇALHO)
# ==========================================
class ProvaMestra(models.Model):
    """Prova base criada pelo professor, contendo diretrizes, cabeçalho customizado e o banco de questões."""
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    titulo = models.CharField(max_length=200, verbose_name="Título da Prova")
    disciplina = models.ForeignKey(Disciplina, on_delete=models.CASCADE, related_name='provas_mestras', verbose_name="Disciplina")
    criador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name="Professor Criador")
    
    # Campos para o Cabeçalho Customizado
    instituicao = models.CharField(max_length=200, default="Instituição de Ensino", verbose_name="Nome da Instituição")
    curso = models.CharField(max_length=150, blank=True, null=True, verbose_name="Curso (Cabeçalho)")
    turma_nome = models.CharField(max_length=100, blank=True, null=True, verbose_name="Turma (Cabeçalho)")
    professor_nome = models.CharField(max_length=150, blank=True, null=True, verbose_name="Nome do Professor (Cabeçalho)")
    observacoes = models.TextField(blank=True, null=True, verbose_name="Quadro de Instruções / Observações (Opcional)")
    
    # Código único da prova para identificação digital / leitura via celular
    codigo_prova = models.CharField(max_length=16, unique=True, blank=True, null=True, verbose_name="Código Único da Prova")
    
    data_criacao = models.DateTimeField(auto_now_add=True, verbose_name="Data de Criação")
    
    class Meta:
        verbose_name = "Prova Mestra"
        verbose_name_plural = "Provas Mestras"
        ordering = ['-data_criacao']

    def save(self, *args, **kwargs):
        if not self.codigo_prova:
            self.codigo_prova = hashlib.md5(f"{self.titulo}-{random.random()}".encode()).hexdigest()[:8].upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.titulo} - {self.disciplina.nome}"


# ==========================================
# 2. VERSÕES DA PROVA (VARIANTES EMBARALHADAS)
# ==========================================
class VersaoProva(models.Model):
    """Representa uma variante específica da prova (Ex: Versão A, Versão B)."""
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    prova_mestra = models.ForeignKey(ProvaMestra, on_delete=models.CASCADE, related_name='versoes', verbose_name="Prova Mestra")
    nome_versao = models.CharField(max_length=50, verbose_name="Identificação da Versão", default="Versão A")
    codigo_hash = models.CharField(max_length=32, unique=True, blank=True, null=True, verbose_name="Código Único / Hash")
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Versão da Prova"
        verbose_name_plural = "Versões de Provas"

    def __str__(self):
        return f"{self.prova_mestra.titulo} ({self.nome_versao})"


# ==========================================
# 3. ITENS DA VERSÃO (QUESTÕES E NOTAS)
# ==========================================
class ItemVersaoProva(models.Model):
    """Associa as questões à versão da prova com ordem e nota."""
    versao_prova = models.ForeignKey(VersaoProva, on_delete=models.CASCADE, related_name='itens', verbose_name="Versão da Prova")
    questao = models.ForeignKey(Questao, on_delete=models.CASCADE, verbose_name="Questão")
    ordem = models.PositiveIntegerField(verbose_name="Número de Ordem na Prova")
    nota = models.DecimalField(max_digits=5, decimal_places=2, default=1.00, verbose_name="Valor da Questão")

    class Meta:
        verbose_name = "Item da Versão da Prova"
        verbose_name_plural = "Itens da Versão da Prova"
        ordering = ['ordem']

    def __str__(self):
        return f"Q{self.ordem} - {self.questao.identificador} ({self.versao_prova.nome_versao})"


# ==========================================
# 4. CORREÇÃO DE PROVA DO ALUNO (GABARITO)
# ==========================================
# No seu arquivo provas/models.py
class CorrecaoProvaAluno(models.Model):
    prova_mestra = models.ForeignKey('ProvaMestra', on_delete=models.CASCADE, related_name='correcoes')
    versao_prova = models.ForeignKey('VersaoProva', on_delete=models.SET_NULL, null=True, blank=True)
    
    # Substituímos a FK de aluno por um campo de texto livre preenchido pelo professor
    nome_aluno = models.CharField(max_length=255, verbose_name="Nome do Aluno")
    turma_nome = models.CharField(max_length=100, blank=True, null=True, verbose_name="Turma / Período")
    imagem_gabarito = models.ImageField(upload_to='gabaritos_alunos/')
    nota_obtida = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)
    processado = models.BooleanField(default=False)
    data_correcao = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.nome_aluno} - {self.prova_mestra.titulo} (Nota: {self.nota_obtida})"