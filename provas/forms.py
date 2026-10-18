# Path: provas/forms.py
from django import forms
from .models import ProvaMestra
from academico.models import Disciplina

class ProvaMestraForm(forms.ModelForm):
    quantidade_versoes = forms.IntegerField(
        initial=2, 
        min_value=1, 
        max_value=50, 
        required=False,  # <--- ADICIONADO: Evita erro de validação ao editar a prova!
        label="Quantidade de Versões (Ex: A, B, C...)",
        widget=forms.NumberInput(attrs={'class': 'form-control'})
    )

    class Meta:
        model = ProvaMestra
        fields = ['titulo', 'disciplina', 'instituicao', 'curso', 'turma_nome', 'professor_nome', 'observacoes']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Prova Bimestral de POO'}),
            'disciplina': forms.Select(attrs={'class': 'form-select'}),
            'instituicao': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nome da Instituição'}),
            'curso': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: Análise e Desenvolvimento de Sistemas'}),
            'turma_nome': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex: 3º Período / Turma A'}),
            'professor_nome': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nome do Professor'}),
            'observacoes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Instruções para a prova (opcional)...'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user:
            self.fields['disciplina'].queryset = Disciplina.objects.filter(professor=user)