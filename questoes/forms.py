# Path: questoes/forms.py
from django import forms
from django.forms import inlineformset_factory
from .models import Questao, Alternativa
from academico.models import Disciplina

class QuestaoForm(forms.ModelForm):
    class Meta:
        model = Questao
        fields = ['disciplina', 'tipo', 'enunciado', 'banca', 'autoral', 'tema', 'subtema', 'imagem', 'gabarito']
        widgets = {
            'enunciado': forms.Textarea(attrs={'rows': 4}),
            'gabarito': forms.Textarea(attrs={'rows': 3}),
            'banca': forms.TextInput(attrs={'placeholder': 'Ex: CESPE, FCC, FGV... (ou marque Autoral)'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user:
            self.fields['disciplina'].queryset = Disciplina.objects.filter(professor=user)

    def clean(self):
        cleaned_data = super().clean()
        banca = cleaned_data.get('banca')
        autoral = cleaned_data.get('autoral')

        if not banca and not autoral:
            raise forms.ValidationError("Informe o nome da Banca organizadora ou marque a caixa 'Questão Autoral'.")
        return cleaned_data

AlternativaFormSet = inlineformset_factory(
    Questao,
    Alternativa,
    fields=['texto', 'imagem', 'correta'],
    extra=5,
    can_delete=True,
    widgets={
        'texto': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Texto da alternativa...'}),
    }
)