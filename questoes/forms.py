# Path: questoes/forms.py
from django import forms
from django.forms import inlineformset_factory
from .models import Questao, Alternativa
from academico.models import Disciplina

class QuestaoForm(forms.ModelForm):
    class Meta:
        model = Questao
        fields = ['disciplina', 'tema', 'subtema', 'tipo', 'enunciado', 'gabarito']
        widgets = {
            'enunciado': forms.Textarea(attrs={'rows': 4, 'class': 'form-control'}),
            'gabarito': forms.Textarea(attrs={'rows': 3, 'class': 'form-control', 'placeholder': 'Informe o gabarito ou resposta comentada...'}),
            'tema': forms.TextInput(attrs={'class': 'form-control'}),
            'subtema': forms.TextInput(attrs={'class': 'form-control'}),
            'disciplina': forms.Select(attrs={'class': 'form-control'}),
            'tipo': forms.Select(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user:
            self.fields['disciplina'].queryset = Disciplina.objects.filter(professor=user)

# Configurado para exibir exatamente 5 alternativas por padrão para questões de múltipla escolha
AlternativaFormSet = inlineformset_factory(
    Questao,
    Alternativa,
    fields=['texto', 'correta'],
    extra=5,
    max_num=5,
    can_delete=True,
    widgets={
        'texto': forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}),
    }
)