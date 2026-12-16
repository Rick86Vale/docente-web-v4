# Path: questoes/models.py
import datetime
import random
import string
import uuid
from decimal import Decimal
from django.db import models
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from academico.models import Disciplina

User = get_user_model()


# ==========================================
# SEÇÃO 1: MODELO DE QUESTÕES E ALTERNATIVAS
# ==========================================

class Questao(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    TIPO_CHOICES = [
        ('MULTIPLA_ESCOLHA', 'Múltipla Escolha'),
        ('CERTO_ERRADO', 'Certo ou Errado'),
        ('DISSERTATIVA', 'Dissertativa'),
    ]

    identificador = models.CharField(
        max_length=20, 
        unique=True, 
        blank=True, 
        verbose_name="Identificador",
        help_text="Gerado automaticamente (ex: LOG26-A1B2)"
    )
    
    disciplina = models.ForeignKey(
        Disciplina, 
        on_delete=models.CASCADE, 
        related_name='questoes',
        verbose_name="Disciplina"
    )
    # Capítulo (aula) da disciplina ao qual a questão se refere. Opcional: questões avulsas
    # e as já existentes continuam sem capítulo. Se a aula for excluída, a questão fica.
    aula = models.ForeignKey(
        'academico.Aula',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='questoes',
        verbose_name="Capítulo (aula)"
    )
    tema = models.CharField(
        max_length=150, 
        blank=True, 
        null=True, 
        verbose_name="Tema (Opcional)"
    )
    subtema = models.CharField(
        max_length=150, 
        blank=True, 
        null=True, 
        verbose_name="Subtema (Opcional)"
    )
    tipo = models.CharField(
        max_length=30, 
        choices=TIPO_CHOICES, 
        verbose_name="Tipo de Questão"
    )

    banca = models.CharField(
        max_length=100, 
        blank=True, 
        null=True, 
        verbose_name="Banca (Opcional)"
    )
    autoral = models.BooleanField(
        default=False, 
        verbose_name="Questão Autoral"
    )

    enunciado = models.TextField(verbose_name="Enunciado da Questão")
    
    imagem = models.ImageField(
        upload_to='questoes_imagens/', 
        blank=True, 
        null=True, 
        verbose_name="Imagem Ilustrativa do Enunciado (Opcional)"
    )

    gabarito = models.TextField(
        blank=True, 
        null=True, 
        verbose_name="Gabarito / Resposta Comentada"
    )
    ano = models.PositiveIntegerField(
        default=datetime.datetime.now().year, 
        editable=False, 
        verbose_name="Ano"
    )
    variacao_de = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='variacoes',
        verbose_name="Variação de",
        help_text="Questão original da qual esta foi gerada (ferramenta \"Gerar variação\")."
    )

    criador = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        verbose_name="Professor Criador",
        limit_choices_to={'tipo_usuario': 'PROFESSOR'}
    )
    data_criacao = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.ano:
            self.ano = datetime.datetime.now().year

        if not self.identificador:
            prefixo = "XXX"
            if self.disciplina and self.disciplina.nome:
                palavras = self.disciplina.nome.split()
                prefixo = "".join([p[0].upper() for p in palavras])[:3].ljust(3, 'X')
            
            ano_str = str(self.ano)[-2:]
            base_prefix = f"{prefixo}{ano_str}-"
            
            while True:
                sufixo = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
                novo_id = f"{base_prefix}{sufixo}"
                
                if not Questao.objects.filter(identificador=novo_id).exists():
                    self.identificador = novo_id
                    break
                    
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.identificador}] ({self.get_tipo_display()}) - {self.enunciado[:40]}..."


# Limite de alternativas por questão (formulário, importação e modelo usam este valor)
MAXIMO_ALTERNATIVAS = 5


class Alternativa(models.Model):
    questao = models.ForeignKey(
        Questao, 
        on_delete=models.CASCADE, 
        related_name='alternativas',
        verbose_name="Questão"
    )
    texto = models.TextField(verbose_name="Texto da Alternativa", blank=True, null=True)
    
    imagem = models.ImageField(
        upload_to='alternativas_imagens/', 
        blank=True, 
        null=True, 
        verbose_name="Imagem da Alternativa (Opcional)"
    )
    
    correta = models.BooleanField(default=False, verbose_name="Alternativa Correta?")

    def clean(self):
        super().clean()
        if self.questao_id:
            outras = Alternativa.objects.filter(questao_id=self.questao_id).exclude(pk=self.pk).count()
            if outras >= MAXIMO_ALTERNATIVAS:
                from django.core.exceptions import ValidationError
                raise ValidationError(f"Uma questão pode ter no máximo {MAXIMO_ALTERNATIVAS} alternativas.")

    def __str__(self):
        status = "Correta" if self.correta else "Incorreta"
        txt = self.texto[:30] if self.texto else "[Apenas Imagem]"
        return f"[{status}] {txt}"


# ==========================================
# SEÇÃO 2: MODELOS DE QUESTIONÁRIOS E AVALIAÇÕES
# ==========================================

class Questionario(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    titulo = models.CharField(max_length=200)
    disciplina = models.ForeignKey('academico.Disciplina', on_delete=models.CASCADE, null=True, blank=True)
    
    # RELAÇÃO ATUALIZADA COM TABELA INTERMEDIÁRIA
    questoes = models.ManyToManyField(Questao, through='QuestaoQuestionario', related_name='questionarios')
    
    criador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    data_criacao = models.DateTimeField(auto_now_add=True)
    
    data_inicio = models.DateTimeField(null=True, blank=True)
    data_fim = models.DateTimeField(null=True, blank=True)
    turmas = models.ManyToManyField('academico.Turma', related_name='questionarios_atribuidos', blank=True)
    liberar_revisao = models.BooleanField(default=False, verbose_name="Liberar Revisão e Gabarito")
    duracao_minutos = models.PositiveIntegerField(
        null=True, blank=True, verbose_name="Duração (minutos)",
        help_text="Tempo que o aluno tem para responder depois de iniciar. Vazio = sem limite (vale só o fechamento)."
    )
    # Acesso por link (respondentes sem cadastro): /q/<token_link>/. Valem o mesmo período e a mesma duração.
    acesso_link = models.BooleanField(default=False, verbose_name="Acesso por link (sem cadastro)")
    token_link = models.CharField(max_length=32, unique=True, null=True, blank=True, editable=False,
                                  verbose_name="Token do link público")
    # Aplicação em sala: cópia aberta na hora para a turma da aula, com as mesmas questões, notas e
    # parâmetros do questionário de origem (que continua com o próprio agendamento e as próprias notas).
    aplicacao_de = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='aplicacoes_em_sala', verbose_name="Aplicação em sala de")

    def gerar_token_link(self):
        """Novo token aleatório (o link anterior deixa de funcionar). Não salva."""
        import secrets
        while True:
            token = secrets.token_urlsafe(16)   # 22 caracteres [A-Za-z0-9_-]
            if not Questionario.objects.filter(token_link=token).exists():
                self.token_link = token
                return token

    def situacao(self, agora=None):
        """'antes' (ainda não abriu), 'encerrado' (fechamento já passou) ou 'aberto'."""
        agora = agora or timezone.now()
        if self.data_inicio and agora < self.data_inicio:
            return 'antes'
        if self.data_fim and agora > self.data_fim:
            return 'encerrado'
        return 'aberto'

    def motivo_bloqueio_questoes(self, agora=None):
        """Por que as questões (e seus valores) não podem mais ser alteradas; None se ainda podem.
        Só se altera antes de abrir: abertura no futuro, ou rascunho (sem abertura e sem turmas).
        Com qualquer tentativa de aluno, fica bloqueado de vez."""
        agora = agora or timezone.now()
        if self.pk and self.tentativas.exists():
            return "alunos já iniciaram este questionário"
        if self.data_inicio:
            if self.data_inicio <= agora:
                return "o questionário já foi aberto aos alunos"
            return None
        if self.pk and self.turmas.exists():
            return "o questionário está disponível às turmas sem data de abertura (já está aberto)"
        if self.acesso_link:
            return "o questionário está disponível pelo link sem data de abertura (já está aberto)"
        return None

    @property
    def pode_alterar_questoes(self):
        return self.motivo_bloqueio_questoes() is None

    @property
    def esta_aberto(self):
        if self.data_inicio and self.data_fim:
            agora = timezone.now()
            return self.data_inicio <= agora <= self.data_fim
        return False

    @property
    def e_aplicacao_em_sala(self):
        return self.aplicacao_de_id is not None

    @property
    def nota_total(self):
        """Retorna a soma das notas de todas as questões do questionário"""
        return sum(item.nota for item in self.itens.all())

    def __str__(self):
        return self.titulo


# NOVO: Tabela intermediária para armazenar a nota/peso de cada questão no questionário
class QuestaoQuestionario(models.Model):
    questionario = models.ForeignKey(Questionario, on_delete=models.CASCADE, related_name='itens')
    questao = models.ForeignKey(Questao, on_delete=models.CASCADE)
    nota = models.DecimalField(max_digits=5, decimal_places=2, default=1.00, verbose_name="Nota da Questão")

    def __str__(self):
        return f"{self.questionario.titulo} - Q{self.questao.id} (Valor: {self.nota})"


class TentativaQuestionario(models.Model):

    questionario = models.ForeignKey(Questionario, on_delete=models.CASCADE, related_name='tentativas')
    # Vazio = respondente sem cadastro (acesso por link): identificado pelo nome que digitou
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='tentativas_questionarios',
                              null=True, blank=True)
    nome_visitante = models.CharField(max_length=120, blank=True, default="", verbose_name="Nome (respondente pelo link)")
    identificacao_visitante = models.CharField(max_length=120, blank=True, default="",
                                               verbose_name="Identificação (matrícula/turma, texto livre)")
    # Identificador público das tentativas pelo link (telas do professor); vazio nas de alunos
    uuid = models.UUIDField(null=True, blank=True, unique=True, editable=False, default=None)
    data_resposta = models.DateTimeField(auto_now_add=True)
    nota_obtida = models.DecimalField(max_digits=5, decimal_places=2, default=0.0,
                                      help_text="Nota final: nota base menos o desconto das infrações (mínimo 0).")
    nota_base = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True,
                                    verbose_name="Nota base", help_text="Soma do valor das questões acertadas, antes dos descontos.")
    desconto_infracoes = models.DecimalField(max_digits=5, decimal_places=2, default=0,
                                             verbose_name="Desconto por infrações")
    finalizado = models.BooleanField(default=False)
    tentativas_iniciadas = models.PositiveIntegerField(default=1)
    semente = models.PositiveBigIntegerField(
        null=True, blank=True, verbose_name="Semente do embaralhamento",
        help_text="Define a ordem (aleatória) de questões e alternativas desta tentativa; fixa enquanto ela durar."
    )
    inicio_tentativa = models.DateTimeField(
        null=True, blank=True, verbose_name="Início da tentativa",
        help_text="Momento em que o aluno abriu a prova pela primeira vez; base do cronômetro."
    )
    finalizado_em = models.DateTimeField(null=True, blank=True, verbose_name="Entregue em")
    tempo_ativo_segundos = models.PositiveIntegerField(
        null=True, blank=True, verbose_name="Tempo ativo (s)",
        help_text="Soma do tempo com a prova visível e em foco (sem contar o tempo fora da aba). Vazio em tentativas antigas."
    )

    @property
    def prazo_final(self):
        """Fim do tempo do aluno: início + duração ou fechamento do questionário, o que vier primeiro.
        None quando não há nenhum dos dois limites."""
        limites = []
        if self.questionario.duracao_minutos and self.inicio_tentativa:
            limites.append(self.inicio_tentativa + datetime.timedelta(minutes=self.questionario.duracao_minutos))
        if self.questionario.data_fim:
            limites.append(self.questionario.data_fim)
        return min(limites) if limites else None

    def segundos_restantes(self, agora=None):
        prazo = self.prazo_final
        if prazo is None:
            return None
        return max(0, int((prazo - (agora or timezone.now())).total_seconds()))

    @property
    def e_visitante(self):
        return self.aluno_id is None

    @property
    def nome_respondente(self):
        if self.aluno_id is None:
            return self.nome_visitante or "Respondente sem nome"
        return self.aluno.get_full_name() or self.aluno.username

    def __str__(self):
        return f"{self.nome_respondente} - {self.questionario.titulo}"


# Desconto aplicado na nota final por infração registrada na tentativa
DESCONTO_POR_INFRACAO = Decimal('0.5')


class InfracaoQuestionario(models.Model):
    """Comportamento suspeito durante a prova, registrado pelo servidor no momento em que ocorre.
    Cada registro desconta DESCONTO_POR_INFRACAO da nota final."""
    SAIU_DA_PAGINA = 'SAIU_DA_PAGINA'
    IMPRESSAO = 'IMPRESSAO'
    DEVTOOLS = 'DEVTOOLS'
    TIPOS = [
        (SAIU_DA_PAGINA, 'Saiu da página / trocou de aba'),
        (IMPRESSAO, 'Tentou imprimir a página'),
        (DEVTOOLS, 'Tentou abrir as ferramentas de desenvolvedor (F12)'),
    ]
    tentativa = models.ForeignKey(TentativaQuestionario, on_delete=models.CASCADE, related_name='infracoes')
    tipo = models.CharField(max_length=20, choices=TIPOS)
    # Questão que estava na tela quando a infração aconteceu (vazio: revisão final ou registro antigo)
    questao = models.ForeignKey(Questao, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    momento = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['momento']
        verbose_name = "Infração em questionário"
        verbose_name_plural = "Infrações em questionários"

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.tentativa}"


class RespostaQuestao(models.Model):
    tentativa = models.ForeignKey(TentativaQuestionario, on_delete=models.CASCADE, related_name='respostas')
    questao = models.ForeignKey(Questao, on_delete=models.CASCADE)
    alternativa_escolhida = models.ForeignKey(Alternativa, on_delete=models.SET_NULL, null=True, blank=True)
    resposta_dissertativa = models.TextField(null=True, blank=True)
    correta = models.BooleanField(default=False)
    # Correção manual das dissertativas pelo professor
    nota_atribuida = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True,
                                         verbose_name="Nota atribuída pelo professor")
    comentario_professor = models.TextField(blank=True, default="", verbose_name="Comentário do professor")
    tempo_segundos = models.PositiveIntegerField(
        null=True, blank=True, verbose_name="Tempo na questão (s)",
        help_text="Segundos ativos com a questão na tela (aba visível e em foco). Vazio em tentativas antigas."
    )
    corrigida = models.BooleanField(default=False, verbose_name="Corrigida pelo professor")
    corrigida_em = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Resposta para Q{self.questao.id} na tentativa {self.tentativa.id}"

## Novos ajustes: Definição de quais alunos irão fazer o questionário
class ExcecaoAlunoQuestionario(models.Model):
    questionario = models.ForeignKey(Questionario, on_delete=models.CASCADE, related_name='excecoes_alunos')
    aluno = models.ForeignKey('academico.Aluno', on_delete=models.CASCADE, related_name='questionarios_individuais')
    ativo = models.BooleanField(default=True, verbose_name="Ativo para este aluno")

    def __str__(self):
        return f"{self.aluno} - {self.questionario.titulo}"


# ==========================================
# SEÇÃO 3: MODELOS DE QUIZ
# ==========================================

class QuizCapitulo(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    titulo = models.CharField(max_length=200, verbose_name="Título do Quiz")
    # Vínculo alterado de Disciplina para Aula
    aula = models.ForeignKey('academico.Aula', on_delete=models.CASCADE, related_name='quizzes', null=True, blank=True)
    questoes = models.ManyToManyField(Questao, related_name='quizzes_integrados', verbose_name="Questões do Quiz")
    data_criacao = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Quiz: {self.titulo} (Aula: {self.aula.titulo if self.aula else 'N/A'})"

class TentativaQuiz(models.Model):
    quiz = models.ForeignKey(QuizCapitulo, on_delete=models.CASCADE, related_name='tentativas')
    aluno = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='tentativas_quizzes')
    data_resposta = models.DateTimeField(auto_now_add=True)
    acertos = models.PositiveIntegerField(default=0)
    erros = models.PositiveIntegerField(default=0)
    finalizado = models.BooleanField(default=False)

    def __str__(self):
        nome_aluno = self.aluno.get_full_name() or self.aluno.username
        return f"{nome_aluno} - {self.quiz.titulo}"


class RespostaQuestaoQuiz(models.Model):
    tentativa = models.ForeignKey(TentativaQuiz, on_delete=models.CASCADE, related_name='respostas_quiz')
    questao = models.ForeignKey(Questao, on_delete=models.CASCADE)
    alternativa_escolhida = models.ForeignKey(Alternativa, on_delete=models.CASCADE)
    correta = models.BooleanField(default=False)

    def __str__(self):
        return f"Resposta Q{self.questao.id} - Tentativa {self.tentativa.id}"