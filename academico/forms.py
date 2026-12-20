# Path: academico/forms.py
from django import forms
from django.forms import inlineformset_factory
from .models import (
    Turma, Instituicao, Disciplina, AreaConhecimento, Aula, 
    Video, PDF, LinkUtil, Tutorial, Evento
)

# ==========================================
# SEÇÃO 1: TURMAS
# ==========================================
class TurmaForm(forms.ModelForm):
    """
    A instituição é digitada no próprio cadastro (texto livre, opcional). Ao salvar,
    reaproveita a instituição do professor com o mesmo nome (sem diferenciar maiúsculas)
    ou cria uma nova. Não é preciso cadastrar a instituição antes.
    """
    instituicao_nome = forms.CharField(
        label="Instituição",
        max_length=200,
        required=False,
        help_text="Opcional. Digite o nome; se ainda não existir, será cadastrada automaticamente.",
        widget=forms.TextInput(attrs={'list': 'instituicoes-sugeridas', 'autocomplete': 'off',
                                      'placeholder': 'Ex.: Instituto Federal do Piauí'}),
    )

    class Meta:
        model = Turma
        fields = ['nome', 'ano', 'disciplinas']
        widgets = {
            'disciplinas': forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        # Instituição logo no início do formulário
        self.order_fields(['instituicao_nome', 'nome', 'ano', 'disciplinas'])
        if self.instance.pk and self.instance.instituicao_id:
            self.initial.setdefault('instituicao_nome', self.instance.instituicao.nome)
        if self.user:
            self.fields['disciplinas'].queryset = Disciplina.objects.filter(professor=self.user).order_by('nome')
        self.fields['disciplinas'].required = False
        self.fields['disciplinas'].help_text = "Os alunos da turma terão acesso às aulas publicadas destas disciplinas."

    def sugestoes_instituicao(self):
        """Nomes já usados pelo professor (para o <datalist> do campo)."""
        if not self.user:
            return []
        return Instituicao.objects.filter(professor=self.user).order_by('nome').values_list('nome', flat=True)

    def clean_instituicao_nome(self):
        return " ".join(self.cleaned_data.get('instituicao_nome', '').split())  # tira espaços extras

    def save(self, commit=True):
        turma = super().save(commit=False)
        dono = turma.professor if turma.professor_id else self.user
        turma.professor = dono
        nome = self.cleaned_data.get('instituicao_nome')
        if nome:
            inst = Instituicao.objects.filter(professor=dono, nome__iexact=nome).first()
            turma.instituicao = inst or Instituicao.objects.create(professor=dono, nome=nome)
        else:
            turma.instituicao = None
        if commit:
            turma.save()
            self.save_m2m()
        return turma


# ==========================================
# SEÇÃO 2: INSTITUIÇÕES
# ==========================================
class InstituicaoForm(forms.ModelForm):
    class Meta:
        model = Instituicao
        fields = ['nome']


# ==========================================
# SEÇÃO 3: ÁREAS DO CONHECIMENTO
# ==========================================
class AreaConhecimentoForm(forms.ModelForm):
    class Meta:
        model = AreaConhecimento
        fields = ['nome']


# ==========================================
# SEÇÃO 4: DISCIPLINAS
# ==========================================
class DisciplinaForm(forms.ModelForm):
    class Meta:
        model = Disciplina
        fields = ['nome', 'area', 'descricao', 'icone']
        widgets = {'icone': forms.HiddenInput()}   # escolhido no seletor visual do template

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user:
            self.fields['area'].queryset = AreaConhecimento.objects.filter(professor=user)

    def clean_icone(self):
        from .icones import valido
        icone = (self.cleaned_data.get('icone') or '').strip()
        if icone and not valido(icone):
            raise forms.ValidationError("Escolha um ícone da lista.")
        return icone


# ==========================================
# SEÇÃO 5: AULAS
# ==========================================
class AulaForm(forms.ModelForm):
    class Meta:
        model = Aula
        fields = ['titulo', 'conteudo', 'publicado', 'sempre_ultima']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control', 'style': 'width: 100%; padding: 10px;'}),
            'conteudo': forms.Textarea(attrs={'class': 'form-control', 'style': 'width: 100%; height: 400px; font-family: monospace;', 'placeholder': 'Escreva o conteúdo da aula em Markdown...'}),
        }


# ==========================================
# SEÇÃO 6: EVENTOS (AGENDA)
# ==========================================
class EventoForm(forms.ModelForm):
    class Meta:
        model = Evento
        fields = ['titulo', 'data', 'descricao']
        widgets = {
            'data': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'titulo': forms.TextInput(attrs={'class': 'form-control'}),
            'descricao': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }


# ==========================================
# SEÇÃO 7: TUTORIAIS
# ==========================================
class TutorialForm(forms.ModelForm):
    """Informações básicas do tutorial. O conteúdo Markdown é editado em página própria.
    A visibilidade não depende de turmas escolhidas: com `liberado`, todos os alunos das
    turmas do professor autor veem o tutorial."""
    class Meta:
        model = Tutorial
        fields = ['titulo', 'descricao', 'imagem', 'imagem_url', 'liberado']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control'}),
            'descricao': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'imagem_url': forms.URLInput(attrs={'class': 'form-control'}),
            'liberado': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {'liberado': 'Liberar para os alunos das minhas turmas'}


# ==========================================
# SEÇÃO 8: FORMSETS (AULAS / RECURSOS)
# ==========================================
# Recursos da aula (vídeos, PDFs e links): rótulos e exemplos citados no passo a passo de cada tela
def _campo_url(exemplo):
    return forms.URLInput(attrs={'placeholder': exemplo, 'inputmode': 'url', 'autocomplete': 'off'})


VideoFormSet = inlineformset_factory(
    Aula, Video, fields=('titulo', 'url', 'thumbnail_url'), extra=1, can_delete=True,
    labels={'titulo': 'Título', 'url': 'Link do vídeo', 'thumbnail_url': 'Capa (opcional)'},
    help_texts={'thumbnail_url': 'Link de uma imagem. Deixe em branco nos vídeos do YouTube: a capa vem sozinha.'},
    widgets={'titulo': forms.TextInput(attrs={'placeholder': 'Ex.: Introdução às redes de computadores'}),
             'url': _campo_url('https://www.youtube.com/watch?v=…'),
             'thumbnail_url': _campo_url('https://… (imagem .jpg ou .png)')})
PDFFormSet = inlineformset_factory(
    Aula, PDF, fields=('titulo', 'link'), extra=1, can_delete=True,
    labels={'titulo': 'Título', 'link': 'Link do PDF'},
    help_texts={'link': 'Link de compartilhamento do Google Drive, OneDrive, Dropbox ou de um site.'},
    widgets={'titulo': forms.TextInput(attrs={'placeholder': 'Ex.: Apostila do capítulo 3'}),
             'link': _campo_url('https://drive.google.com/file/d/…/view')})
LinkUtilFormSet = inlineformset_factory(
    Aula, LinkUtil, fields=('titulo', 'url'), extra=1, can_delete=True,
    labels={'titulo': 'Título', 'url': 'Link (endereço do site)'},
    widgets={'titulo': forms.TextInput(attrs={'placeholder': 'Ex.: Simulador de sub-redes'}),
             'url': _campo_url('https://…')})

# ==========================================
# SEÇÃO 9: ALUNOS DA TURMA (inclusão manual, CSV e remoção)
# ==========================================
class AdicionarAlunoTurmaForm(forms.Form):
    """
    Inclusão manual. Informe a matrícula (ou o e-mail) de um aluno já cadastrado para
    apenas vinculá-lo, ou nome + sobrenome (+ e-mail opcional) para cadastrar um novo.
    """
    matricula = forms.CharField(label="Matrícula (se o aluno já tem conta)", max_length=150, required=False,
                                widget=forms.TextInput(attrs={'placeholder': 'Ex.: NJT2026162', 'autocomplete': 'off'}))
    nome = forms.CharField(label="Nome", max_length=150, required=False)
    sobrenome = forms.CharField(label="Sobrenome", max_length=150, required=False)
    email = forms.EmailField(label="E-mail", required=False)

    def clean(self):
        dados = super().clean()
        if not dados.get('matricula') and not dados.get('email') and not (dados.get('nome') and dados.get('sobrenome')):
            raise forms.ValidationError(
                "Informe a matrícula ou o e-mail de um aluno já cadastrado, ou nome e sobrenome para cadastrar um novo.")
        return dados


class ImportarAlunosCSVForm(forms.Form):
    arquivo = forms.FileField(label="Arquivo CSV",
                              widget=forms.ClearableFileInput(attrs={'accept': '.csv,text/csv'}))

    def clean_arquivo(self):
        arquivo = self.cleaned_data['arquivo']
        if not arquivo.name.lower().endswith('.csv'):
            raise forms.ValidationError("Envie um arquivo com extensão .csv.")
        return arquivo


class ConfirmarSenhaProfessorForm(forms.Form):
    """Confirmação de ação destrutiva com a senha do professor logado (check_password)."""
    senha = forms.CharField(label="Sua senha", strip=False, required=False,
                            widget=forms.PasswordInput(attrs={'autocomplete': 'current-password', 'autofocus': True}))

    def __init__(self, *args, usuario=None, erro_senha="Senha incorreta. O aluno não foi removido.", **kwargs):
        self.usuario = usuario
        self.erro_senha = erro_senha
        super().__init__(*args, **kwargs)

    def clean_senha(self):
        senha = self.cleaned_data.get('senha', '')
        if not senha:
            raise forms.ValidationError("Digite sua senha para confirmar.")
        if not (self.usuario and self.usuario.check_password(senha)):
            raise forms.ValidationError(self.erro_senha)
        return senha
