# Path: usuarios/forms.py

from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import CustomUser
import random
import datetime
import string

def gerar_matricula(nome, sobrenome):
    """
    Matrícula (login) do aluno: 1ª letra do nome + 1ª do sobrenome + 1 letra aleatória
    + ano atual + 3 dígitos aleatórios. Ex.: NJT2026162. Garante que não existe.
    Usada no autocadastro, na inclusão manual pelo professor e na importação CSV.
    """
    ini_nome = (nome.strip()[:1] or "X").upper()
    ini_sobrenome = (sobrenome.strip()[:1] or "X").upper()
    ano = str(datetime.date.today().year)
    while True:
        letras = f"{ini_nome}{ini_sobrenome}{random.choice(string.ascii_uppercase)}"
        matricula = f"{letras}{ano}{random.randint(100, 999)}"
        if not CustomUser.objects.filter(username=matricula).exists():
            return matricula


# --- Formulário do Aluno (Mantém a lógica do número da matrícula automática) ---
class AlunoRegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=150, required=True, label="Nome")
    last_name = forms.CharField(max_length=150, required=True, label="Sobrenome")

    class Meta:
        model = CustomUser
        fields = ('first_name', 'last_name', 'email')

    def save(self, commit=True):
        user = super().save(commit=False)
        user.tipo_usuario = 'ALUNO'
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']

        user.username = gerar_matricula(user.first_name, user.last_name)
        if commit:
            user.save()
        return user

# --- Novo Formulário do Professor (Username escolhido pelo usuário) ---
class ProfessorRegistrationForm(UserCreationForm):
    username = forms.CharField(label="Nome de Usuário (Login)")
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=150, required=True, label="Nome")
    last_name = forms.CharField(max_length=150, required=True, label="Sobrenome")

    class Meta:
        model = CustomUser
        fields = ('username', 'first_name', 'last_name', 'email')

    def save(self, commit=True):
        user = super().save(commit=False)
        user.tipo_usuario = 'PROFESSOR'
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.username = self.cleaned_data['username'] # Usa o que ele escolheu
        
        if commit:
            user.save()
        return user



# --- Cadastro de usuários pelo ADMINISTRADOR (qualquer perfil) ---
class CadastroUsuarioAdminForm(UserCreationForm):
    """Cria administrador, professor ou aluno. Senha validada pelos validadores do projeto
    (AUTH_PASSWORD_VALIDATORS). Aluno sem login informado recebe a matrícula automática."""
    tipo_usuario = forms.ChoiceField(label="Perfil", choices=CustomUser.TIPO_USUARIO_CHOICES,
                                     widget=forms.RadioSelect, initial='PROFESSOR')
    first_name = forms.CharField(max_length=150, label="Nome")
    last_name = forms.CharField(max_length=150, label="Sobrenome")
    email = forms.EmailField(label="E-mail", required=False)
    username = forms.CharField(
        max_length=150, required=False, label="Login (nome de usuário)",
        help_text="Letras, números e @ . + - _. Para aluno, deixe vazio para gerar a matrícula automática.")
    liberacao = forms.ChoiceField(
        label="Liberação inicial do professor", required=False, initial='teste',
        choices=[('teste', 'Teste · 15 dias a partir do primeiro acesso'), ('mensal', 'Mensal · 30 dias'),
                 ('trimestral', 'Trimestral · 90 dias'), ('', 'Não liberar agora (fica aguardando)')])
    acesso_painel_django = forms.BooleanField(
        required=False, initial=False, label="Acesso total ao Painel Django (superusuário)",
        help_text="Só para administradores. Permite alterar e apagar qualquer registro pelo /admin/; marque apenas para quem cuida do sistema.")

    class Meta:
        model = CustomUser
        fields = ('tipo_usuario', 'first_name', 'last_name', 'email', 'username')

    def clean_first_name(self):
        return self.cleaned_data['first_name'].strip()

    def clean_last_name(self):
        return self.cleaned_data['last_name'].strip()

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if email and CustomUser.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Já existe um usuário com este e-mail.")
        return email

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if username:
            if not all(c.isalnum() or c in '@.+-_' for c in username):
                raise forms.ValidationError("Use só letras, números e @ . + - _ (sem espaços).")
            if CustomUser.objects.filter(username__iexact=username).exists():
                raise forms.ValidationError("Este login já está em uso.")
        return username

    def clean(self):
        dados = super().clean()
        tipo = dados.get('tipo_usuario')
        if tipo in ('PROFESSOR', 'ADMIN'):
            if not dados.get('username') and 'username' not in self.errors:
                self.add_error('username', "Informe o login para professor ou administrador.")
            if not dados.get('email') and 'email' not in self.errors:
                self.add_error('email', "Informe o e-mail para professor ou administrador.")
        return dados

    def _post_clean(self):
        # O login do aluno pode vir vazio (matrícula gerada no save): preenche antes da validação
        # do modelo, senão o UserCreationForm acusaria "campo obrigatório"/duplicado.
        if not self.cleaned_data.get('username') and self.cleaned_data.get('tipo_usuario') == 'ALUNO':
            self.cleaned_data['username'] = gerar_matricula(self.cleaned_data.get('first_name', ''),
                                                           self.cleaned_data.get('last_name', ''))
        super()._post_clean()

    def save(self, commit=True):
        user = super().save(commit=False)
        tipo = self.cleaned_data['tipo_usuario']
        user.tipo_usuario = tipo
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.email = self.cleaned_data.get('email') or ''
        user.username = self.cleaned_data['username']
        # Administrador entra como equipe (is_staff); o acesso total ao /admin/ só se marcado
        user.is_staff = tipo == 'ADMIN'
        user.is_superuser = tipo == 'ADMIN' and self.cleaned_data.get('acesso_painel_django', False)
        if commit:
            user.save()
            if tipo == 'ALUNO':
                from academico.models import Aluno
                Aluno.objects.get_or_create(user=user)
        return user
