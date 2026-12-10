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

