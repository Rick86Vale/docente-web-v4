# Path: questoes/forms.py
from django import forms
from django.forms import inlineformset_factory
from .models import Questao, Alternativa
from academico.models import Disciplina

class QuestaoForm(forms.ModelForm):
    class Meta:
        model = Questao
        fields = ['disciplina', 'tema', 'subtema', 'tipo', 'enunciado', 'imagem', 'gabarito']
        widgets = {
            'enunciado': forms.Textarea(attrs={'rows': 4}),
            'gabarito': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user:
            self.fields['disciplina'].queryset = Disciplina.objects.filter(professor=user)


AlternativaFormSet = inlineformset_factory(
    Questao,
    Alternativa,
    fields=['texto', 'imagem', 'correta'],
    extra=4,
    can_delete=True,
    widgets={
        'texto': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Texto da alternativa...'}),
    }
)