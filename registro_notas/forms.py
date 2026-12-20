# Path: registro_notas/forms.py
from django import forms

from .models import Atividade, RegistroNotas


class ConfigurarRegistroForm(forms.ModelForm):
    quantidade = forms.IntegerField(
        min_value=1, max_value=RegistroNotas.MAX_PERIODOS, label="Quantidade de períodos",
        help_text="Ex.: 4 bimestres, 3 trimestres. Diminuir passa as atividades dos períodos removidos para o último.")

    class Meta:
        model = RegistroNotas
        fields = ['regime', 'escala', 'periodo_atual', 'calculo_prova', 'peso_prova', 'ausente_conta_zero',
                  'importar_questionarios', 'importar_quiz', 'automaticas_entram_na_media', 'visivel_aluno']
        widgets = {'regime': forms.RadioSelect, 'calculo_prova': forms.RadioSelect}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['periodo_atual'].queryset = self.instance.periodos.order_by('ordem')
        self.fields['periodo_atual'].empty_label = None
        self.fields['periodo_atual'].required = False
        if not self.is_bound:
            self.initial.setdefault('quantidade', self.instance.periodos.count() or
                                    RegistroNotas.QUANTIDADE_SUGERIDA[self.instance.regime])

    def clean_escala(self):
        escala = self.cleaned_data['escala']
        if escala is None or escala <= 0:
            raise forms.ValidationError("A escala precisa ser maior que zero (ex.: 10 ou 100).")
        return escala

    def clean_peso_prova(self):
        peso = self.cleaned_data['peso_prova']
        if peso > 100:
            raise forms.ValidationError("O peso das provas vai de 0 a 100%.")
        return peso


class AtividadeForm(forms.ModelForm):
    """Atividade manual: tudo editável. Automática (questionário/quiz): nome e valor vêm da origem."""

    class Meta:
        model = Atividade
        fields = ['titulo', 'periodo', 'tipo', 'nota_maxima', 'peso', 'contabilizar', 'data']
        widgets = {'data': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'titulo': forms.TextInput(attrs={'placeholder': 'Ex.: Lista 01, Trabalho Prático, Laboratório 2'})}

    def __init__(self, *args, registro, **kwargs):
        super().__init__(*args, **kwargs)
        # Períodos com as notas enviadas não recebem atividades (nem novas, nem movidas para lá)
        self.fields['periodo'].queryset = registro.periodos.filter(notas_enviadas_em__isnull=True).order_by('ordem')
        self.fields['periodo'].empty_label = None
        if self.instance.pk and self.instance.automatica:
            for campo in ('titulo', 'nota_maxima', 'data'):
                self.fields[campo].disabled = True
                self.fields[campo].help_text = "Vem do questionário/quiz e é atualizado sozinho."

    def clean_nota_maxima(self):
        v = self.cleaned_data['nota_maxima']
        if v is None or v <= 0:
            raise forms.ValidationError("A nota máxima precisa ser maior que zero.")
        return v

    def clean_peso(self):
        v = self.cleaned_data['peso']
        if v is None or v < 0:
            raise forms.ValidationError("O peso não pode ser negativo (use 0 para não pesar na média).")
        return v
