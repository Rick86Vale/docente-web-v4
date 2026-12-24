# Path: academico/models.py
import datetime
import random
import string
import uuid
from django.db import models
from .slides_modelos import ESCOLHAS_MODELO_SLIDES, MODELO_PADRAO
from django.contrib.auth import get_user_model
from django import forms

from django.contrib.auth.models import User



# Obtém o modelo de usuário configurado no projeto
User = get_user_model()

# ==========================================
# SEÇÃO 1: ESTRUTURA GERAL E INSTITUCIONAL
# ==========================================

# 1. Área de Conhecimento
class AreaConhecimento(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    nome = models.CharField(max_length=100)
    professor = models.ForeignKey(User, on_delete=models.CASCADE)

    def __str__(self):
        return self.nome

# 2. Instituição: A raiz do sistema
class Instituicao(models.Model):
    """Opcional: criada/reaproveitada automaticamente pelo nome digitado no cadastro da Turma."""
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    nome = models.CharField(max_length=200, verbose_name="Nome da Instituição")
    professor = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        limit_choices_to={'tipo_usuario': 'PROFESSOR'},
        verbose_name="Professor Responsável"
    )

    def __str__(self):
        return self.nome

# 3. Disciplina
class Disciplina(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    codigo = models.CharField(
        max_length=20, 
        unique=True, 
        blank=True, 
        verbose_name="Código da Disciplina",
        help_text="Gerado automaticamente (ex: LOG2026001)"
    )
    nome = models.CharField(max_length=200, verbose_name="Disciplina")
    descricao = models.TextField(verbose_name="Descrição", blank=True, null=True)
    
    # Novos campos de controle de data
    data_criacao = models.DateTimeField(auto_now_add=True, verbose_name="Data de Criação", null=True, blank=True)
    data_atualizacao = models.DateTimeField(auto_now=True, verbose_name="Última Atualização", null=True, blank=True)
    
    area = models.ForeignKey(
        AreaConhecimento, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='disciplinas',
        verbose_name="Área do Conhecimento"
    )
    
    professor = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        limit_choices_to={'tipo_usuario': 'PROFESSOR'},
        verbose_name="Professor Responsável"
    )

    # Modelo visual usado em todos os slides das aulas desta disciplina (academico/slides_modelos.py)
    modelo_slides = models.CharField(
        max_length=20, choices=ESCOLHAS_MODELO_SLIDES, default=MODELO_PADRAO,
        verbose_name="Modelo visual dos slides",
    )
    # Padrão de cores da disciplina: {"angulo": 135, "cores": ["#hex", ...]} (academico/gradientes.py).
    # Atribuído automaticamente na criação, diferente das outras disciplinas do professor.
    gradiente = models.JSONField(default=dict, blank=True, verbose_name="Padrão de cores (gradiente)")
    # Ícone do centro de ícones (academico/icones.py; sprite static/img/icones-disciplinas.svg). Vazio = livro.
    icone = models.CharField(max_length=40, blank=True, default='', verbose_name="Ícone")

    # Disciplina concluída: continua visível (visualizar, imprimir, exportar), mas o conteúdo fica
    # travado contra edição até ser reaberta. Concluir e reabrir exigem a senha do professor.
    concluida = models.BooleanField(default=False, verbose_name="Concluída")
    data_conclusao = models.DateTimeField(null=True, blank=True, verbose_name="Concluída em")

    def save(self, *args, **kwargs):
        from . import gradientes
        if not gradientes.valido(self.gradiente) and self.professor_id:
            outras = Disciplina.objects.exclude(pk=self.pk)
            self.gradiente = gradientes.escolher(
                outras.filter(professor_id=self.professor_id).values_list('gradiente', flat=True),
                outras.values_list('gradiente', flat=True))
        if not self.codigo:
            ano = datetime.datetime.now().year
            palavras = self.nome.split()
            # Gera prefixo de 3 letras com base no nome, preenche com 'X' se necessário
            prefixo = "".join([p[0].upper() for p in palavras])[:3].ljust(3, 'X')
            
            # Busca o último registro para incrementar o sequencial
            ultimo = Disciplina.objects.filter(codigo__startswith=f"{prefixo}{ano}").order_by('codigo').last()
            
            sequencial = 1
            if ultimo:
                try:
                    sequencial = int(ultimo.codigo[-3:]) + 1
                except (ValueError, IndexError):
                    sequencial = 1
            
            self.codigo = f"{prefixo}{ano}{sequencial:03d}"
        
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.codigo} - {self.nome}"

    @property
    def gradiente_css(self):
        from .gradientes import css
        return css(self.gradiente)

    @property
    def cor_destaque(self):
        from .gradientes import cor_base
        return cor_base(self.gradiente)

# 4. Turma: Vinculada à Instituição e possui M2M com Disciplina
# Letras maiúsculas e números, sem os que se confundem ao ditar/ler (0/O, 1/I/L)
ALFABETO_CODIGO_TURMA = ''.join(c for c in string.ascii_uppercase + string.digits if c not in '0O1IL')
TAMANHO_CODIGO_TURMA = 5


def gerar_codigo_convite():
    """Código de convite novo e único: 5 caracteres alfanuméricos (ex.: K7M2Q)."""
    while True:
        codigo = ''.join(random.choices(ALFABETO_CODIGO_TURMA, k=TAMANHO_CODIGO_TURMA))
        if not Turma.objects.filter(codigo_convite=codigo).exists():
            return codigo


class Turma(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    # Dono da turma. Antes era descoberto via instituicao.professor; agora é direto,
    # para a instituição poder ser opcional.
    professor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='turmas_professor',
        limit_choices_to={'tipo_usuario': 'PROFESSOR'},
        verbose_name="Professor Responsável",
    )
    # Opcional: informada pelo nome no próprio cadastro da turma (TurmaForm reaproveita
    # ou cria o registro). Apagar a instituição não apaga mais as turmas.
    instituicao = models.ForeignKey(
        Instituicao,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='turmas',
        verbose_name="Instituição"
    )
    nome = models.CharField(max_length=100, verbose_name="Nome da Turma")
    ano = models.PositiveIntegerField(default=datetime.datetime.now().year)
    disciplinas = models.ManyToManyField(
        Disciplina, 
        related_name='turmas', 
        blank=True,
        verbose_name="Disciplinas vinculadas"
    )

    # Código que o aluno digita para entrar na turma: 5 caracteres alfanuméricos (ver gerar_codigo_convite)
    codigo_convite = models.CharField(max_length=5, unique=True, editable=False, blank=True)
    # Desligado: o link e o código de convite param de aceitar matrículas (o professor ainda inclui alunos)
    convite_ativo = models.BooleanField(default=True, verbose_name="Aceita matrículas pelo link e pelo código")

    def __str__(self):
        return f"{self.nome} ({self.ano})"

    @property
    def instituicao_nome(self):
        return self.instituicao.nome if self.instituicao_id else ""

    def save(self, *args, **kwargs):
        if not self.codigo_convite:
            self.codigo_convite = gerar_codigo_convite()
        super().save(*args, **kwargs)


# ==========================================
# SEÇÃO 2: CONTEÚDO E RECURSOS DIDÁTICOS
# ==========================================

# 1. Aula
class Aula(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    disciplina = models.ForeignKey(
        Disciplina, 
        on_delete=models.CASCADE, 
        related_name='aulas',
        verbose_name="Disciplina"
    )
    titulo = models.CharField(max_length=200, verbose_name="Título da Aula")
    conteudo = models.TextField(verbose_name="Conteúdo da Aula")
    data_criacao = models.DateTimeField(auto_now_add=True, verbose_name="Data de Criação")
    ordem = models.PositiveIntegerField(default=1, verbose_name="Ordem da Aula")
    
    # Campo de Publicação
    publicado = models.BooleanField(default=False, verbose_name="Publicado")
    
    # Campo de Controle de Edição
    edicao_concluida = models.BooleanField(default=False, verbose_name="Edição Concluída")
    
    # Campo para fixar como última aula
    sempre_ultima = models.BooleanField(
        default=False, 
        verbose_name="Manter sempre como última aula",
        help_text="Se marcado, esta aula ficará sempre no final da lista."
    )

    class Meta:
        ordering = ['ordem']
        unique_together = ['disciplina', 'ordem']

    def save(self, *args, **kwargs):
        # 1. Se esta aula está sendo marcada como sempre_ultima, desmarca as outras
        if self.sempre_ultima:
            Aula.objects.filter(disciplina=self.disciplina).exclude(pk=self.pk).update(sempre_ultima=False)
        
        # Se for uma aula NOVA (ainda sem pk), vamos garantir que ela entre antes da "sempre_ultima" se ela existir
        if not self.pk and not self.sempre_ultima:
            ultima_fixa = Aula.objects.filter(disciplina=self.disciplina, sempre_ultima=True).first()
            if ultima_fixa:
                # Pega a ordem que a aula fixa tinha e atribui à nova aula
                self.ordem = ultima_fixa.ordem
                # Incrementa a ordem da aula fixa para que ela continue sendo a última
                ultima_fixa.ordem += 1
                ultima_fixa.save(update_fields=['ordem'])

        super().save(*args, **kwargs)
        
        # 2. Garante que se esta aula é a "sempre_ultima", ela fique rigorosamente no final
        if self.sempre_ultima:
            max_ordem = Aula.objects.filter(disciplina=self.disciplina).exclude(pk=self.pk).aggregate(models.Max('ordem'))['ordem__max'] or 0
            if self.ordem <= max_ordem:
                self.ordem = max_ordem + 1
                Aula.objects.filter(pk=self.pk).update(ordem=self.ordem)
                
    
class AulaLida(models.Model):
    # Use 'Aluno' e 'Aula' como strings para o Django resolver depois
    aluno = models.ForeignKey('academico.Aluno', on_delete=models.CASCADE)
    aula = models.ForeignKey('academico.Aula', on_delete=models.CASCADE)
    data_leitura = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('aluno', 'aula')
    
# 2. Recursos (Vídeos)
class Video(models.Model):
    aula = models.ForeignKey('Aula', related_name='videos', on_delete=models.CASCADE)
    titulo = models.CharField(max_length=200)
    url = models.URLField()
    thumbnail_url = models.URLField(blank=True, null=True, help_text="Opcional: link da imagem da capa")

    @property
    def youtube_id(self):
        """ID do vídeo em links do YouTube (watch?v=, youtu.be/, /shorts/, /embed/, /live/)."""
        import re
        from urllib.parse import urlparse, parse_qs
        u = urlparse(self.url or "")
        host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
        if host == "youtu.be":
            candidato = u.path.strip("/").split("/")[0]
        elif host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
            candidato = parse_qs(u.query).get("v", [""])[0]
            m = re.match(r"^/(?:shorts|embed|live|v)/([^/?#]+)", u.path)
            if not candidato and m:
                candidato = m.group(1)
        else:
            return None
        return candidato if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidato or "") else None

    def get_thumbnail(self):
        # 1. Capa cadastrada pelo professor
        if self.thumbnail_url:
            return self.thumbnail_url
        # 2. Capa do próprio YouTube
        if self.youtube_id:
            return f"https://img.youtube.com/vi/{self.youtube_id}/hqdefault.jpg"
        # 3. Imagem padrão (vídeos de outros sites)
        from django.templatetags.static import static
        return static("img/video-padrao.svg")

    def __str__(self):
        return self.titulo
    
# 3. Recursos (PDF)
class PDF(models.Model):
    aula = models.ForeignKey('Aula', related_name='pdfs', on_delete=models.CASCADE)
    titulo = models.CharField(max_length=200)
    link = models.URLField(help_text="Cole o link do PDF hospedado (Google Drive, Dropbox, etc.)")

    @property
    def dominio(self):
        """Site de origem, para mostrar ao lado do título (ex.: pt.wikipedia.org)."""
        from urllib.parse import urlparse
        return (urlparse(self.link or "").hostname or "").removeprefix("www.")


    def __str__(self):
        return self.titulo

# 4. Recursos (Links Úteis)
class LinkUtil(models.Model):
    aula = models.ForeignKey('Aula', related_name='links_uteis', on_delete=models.CASCADE)
    titulo = models.CharField(max_length=200)
    url = models.URLField()

    @property
    def dominio(self):
        """Site de origem, para mostrar ao lado do título (ex.: pt.wikipedia.org)."""
        from urllib.parse import urlparse
        return (urlparse(self.url or "").hostname or "").removeprefix("www.")


    def __str__(self):
        return self.titulo

# 5. Manual do Professor
class ComentarioContextual(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    aula = models.ForeignKey(
        'Aula', 
        on_delete=models.CASCADE, 
        related_name='comentarios_contextuais',
        verbose_name="Aula"
    )
    professor = models.ForeignKey(
        User, 
        on_delete=models.CASCADE,
        verbose_name="Professor"
    )
    identificador_ancora = models.CharField(
        max_length=50, 
        help_text="Identificador ou termo do texto onde esta nota se aplica"
    )
    texto = models.TextField(
        verbose_name="Comentário do Professor"
    )
    data_criacao = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Comentário Contextual"
        verbose_name_plural = "Comentários Contextuais"
        ordering = ['data_criacao']

    def __str__(self):
        return f"Nota de {self.professor.username} em [{self.identificador_ancora}]"


# ==========================================
# SEÇÃO 3: USUÁRIOS, ACESSOS E PERFIS
# ==========================================

# 1. Convite
class Convite(models.Model):
    email = models.EmailField(unique=True)
    token = models.CharField(max_length=64, unique=True)
    tipo_usuario = models.CharField(max_length=20, choices=[('PROFESSOR', 'Professor'), ('ALUNO', 'Aluno')])
    usado = models.BooleanField(default=False)

# 2. Aluno
class Aluno(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    # Mudamos o related_name para algo que NÃO existe em nenhum outro lugar
    turmas = models.ManyToManyField(Turma, related_name='alunos_na_turma', blank=True)
    

    def __str__(self):
        return self.user.get_full_name() or self.user.username


# ==========================================
# SEÇÃO 4: FUNCIONALIDADES E SUPLEMENTOS
# ==========================================

# 1. Tutoriais
class Tutorial(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    titulo = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True, null=True)
    descricao = models.TextField(blank=True, null=True, help_text="Descrição curta do tutorial")
    conteudo = models.TextField(blank=True, null=True, help_text="Conteúdo em Markdown")
    
    imagem = models.ImageField(upload_to='tutoriais/', blank=True, null=True)
    imagem_url = models.URLField(max_length=500, blank=True, null=True, help_text="Ou cole o link de uma imagem externa")
    
    # Professor criador
    professor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tutoriais_criados')
    
    # Novo campo: Vincula o tutorial diretamente a quais turmas ele estará disponível
    turmas = models.ManyToManyField(Turma, related_name='tutoriais', blank=True, verbose_name="Turmas com acesso")

    data_criacao = models.DateTimeField(auto_now_add=True)
    data_atualizacao = models.DateTimeField(auto_now=True)
    # Liberação para alunos: False = rascunho (só o professor autor vê); True = todos os alunos
    # das turmas do professor autor podem listar e ler. Regra aplicada em tutoriais_visiveis_para().
    liberado = models.BooleanField(default=False, verbose_name="Liberado para alunos")

    def __str__(self):
        return f"{self.titulo} - ({self.professor.username})"

# 2. Avisos e Comunicações
class Aviso(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    turma = models.ForeignKey('academico.Turma', on_delete=models.CASCADE, related_name='avisos')
    titulo = models.CharField(max_length=200)
    conteudo = models.TextField()
    PRIORIDADES = [('BAIXA', 'Informativo'), ('ALTA', 'Urgente')]
    prioridade = models.CharField(max_length=10, choices=PRIORIDADES, default='BAIXA')
    fixado = models.BooleanField(default=False)
    data_criacao = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fixado', '-data_criacao']

# 3. Evento
class Evento(models.Model):
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name='eventos')
    titulo = models.CharField(max_length=100)
    data = models.DateField()
    descricao = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.titulo} - {self.data}"

# 4. Notas Avulsas / Importadas por CSV
class NotaAluno(models.Model):
    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name='notas_avulsas')
    disciplina = models.ForeignKey(Disciplina, on_delete=models.CASCADE, related_name='notas_disciplina', null=True, blank=True, verbose_name="Disciplina")
    titulo = models.CharField(max_length=200, verbose_name="Título / Descrição da Nota")
    nota = models.DecimalField(max_digits=5, decimal_places=2, verbose_name="Nota")
    data_registro = models.DateTimeField(auto_now_add=True)
    professor = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="Professor Responsável")

    class Meta:
        verbose_name = "Nota do Aluno"
        verbose_name_plural = "Notas dos Alunos"
        ordering = ['-data_registro']

    def __str__(self):
        return f"{self.aluno.user.username} - {self.disciplina} - {self.titulo}: {self.nota}"