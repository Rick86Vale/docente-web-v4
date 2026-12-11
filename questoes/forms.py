# Path: questoes/forms.py
from django import forms
from django.core.validators import MaxValueValidator
from django.forms import BaseInlineFormSet, inlineformset_factory
from .models import Questao, Alternativa, MAXIMO_ALTERNATIVAS
from academico.models import Aula, Disciplina

# Quantidade mínima de alternativas preenchidas por tipo de questão
MINIMO_ALTERNATIVAS = {
    'MULTIPLA_ESCOLHA': 2,
    'CERTO_ERRADO': 2,
}


def rotulos_de_capitulos(aulas):
    """{pk da aula: rótulo} com a numeração do site: 'Apresentação — Título' para a primeira
    aula da disciplina e 'Cap. N — Título' para as demais. `aulas` deve vir ordenada por
    disciplina e ordem (todas as aulas de cada disciplina, para a numeração bater)."""
    rotulos, posicao = {}, {}
    for aula in aulas:
        n = posicao.get(aula.disciplina_id, 0)
        posicao[aula.disciplina_id] = n + 1
        rotulos[aula.pk] = f"Cap. {n} — {aula.titulo}" if n else f"Apresentação — {aula.titulo}"
    return rotulos


class SelectCapitulo(forms.Select):
    """Select de capítulos com data-disciplina em cada opção: o JavaScript da página
    mostra apenas os capítulos da disciplina escolhida."""

    def __init__(self, *args, **kwargs):
        self.disciplina_da_opcao = {}
        super().__init__(*args, **kwargs)

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcao = super().create_option(name, value, label, selected, index, subindex, attrs)
        chave = str(getattr(value, 'value', value) or '')
        if chave in self.disciplina_da_opcao:
            opcao['attrs']['data-disciplina'] = self.disciplina_da_opcao[chave]
        return opcao


class CapituloChoiceField(forms.ModelChoiceField):
    """Mostra o capítulo como no site: 'Apresentação' (sem número) ou 'Cap. 3 — Título'."""

    def __init__(self, *args, **kwargs):
        self.rotulos = {}
        super().__init__(*args, **kwargs)

    def label_from_instance(self, aula):
        return self.rotulos.get(aula.pk, aula.titulo)


class QuestaoForm(forms.ModelForm):
    aula = CapituloChoiceField(
        queryset=Aula.objects.none(),
        required=False,
        label="Capítulo (aula)",
        empty_label="— Sem capítulo (questão avulsa) —",
        widget=SelectCapitulo,
        help_text="Lista apenas os capítulos da disciplina escolhida acima.",
    )

    class Meta:
        model = Questao
        fields = ['disciplina', 'aula', 'tipo', 'enunciado', 'banca', 'autoral', 'tema', 'subtema', 'imagem', 'gabarito']
        labels = {
            'disciplina': 'Disciplina', 'tipo': 'Tipo de questão', 'enunciado': 'Enunciado',
            'banca': 'Banca', 'autoral': 'Questão autoral', 'tema': 'Tema', 'subtema': 'Subtema',
            'imagem': 'Imagem do enunciado', 'gabarito': 'Gabarito',
        }
        widgets = {
            'enunciado': forms.Textarea(attrs={'rows': 5, 'placeholder': 'Escreva aqui a pergunta ou o comando da questão...'}),
            'gabarito': forms.Textarea(attrs={'rows': 3}),
            'banca': forms.TextInput(attrs={'placeholder': 'Ex.: CESPE, FCC, FGV... (ou marque "Questão autoral")'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if user:
            disciplinas = Disciplina.objects.filter(professor=user)
            self.fields['disciplina'].queryset = disciplinas
            aulas = Aula.objects.filter(disciplina__in=disciplinas).select_related('disciplina').order_by('disciplina__nome', 'ordem')
        else:
            aulas = Aula.objects.none()
        campo = self.fields['aula']
        campo.queryset = aulas
        # Rótulos e disciplina de cada capítulo (numeração igual à do site)
        campo.rotulos = rotulos_de_capitulos(aulas)
        for aula in aulas:
            campo.widget.disciplina_da_opcao[str(aula.pk)] = str(aula.disciplina_id)

    def clean(self):
        cleaned_data = super().clean()
        banca = (cleaned_data.get('banca') or '').strip()
        autoral = cleaned_data.get('autoral')
        disciplina = cleaned_data.get('disciplina')
        aula = cleaned_data.get('aula')

        if not banca and not autoral:
            mensagem = "Informe o nome da banca organizadora ou marque \"Questão autoral\"."
            self.add_error('banca', mensagem)
        if autoral:
            cleaned_data['banca'] = ''   # questão autoral não tem banca

        if aula and disciplina and aula.disciplina_id != disciplina.pk:
            self.add_error('aula', "Este capítulo não pertence à disciplina escolhida. Escolha um capítulo da mesma disciplina.")
        return cleaned_data


class BaseAlternativaFormSet(BaseInlineFormSet):
    """Valida as alternativas conforme o tipo da questão (definido pela view em .tipo)."""

    tipo = None
    # Mensagem do validate_max do Django (envio com mais formulários do que o permitido)
    default_error_messages = {
        **BaseInlineFormSet.default_error_messages,
        'too_many_forms': f"Uma questão pode ter no máximo {MAXIMO_ALTERNATIVAS} alternativas. "
                          "Remova as excedentes antes de salvar.",
    }

    def clean(self):
        super().clean()
        if any(self.errors) or self.tipo not in MINIMO_ALTERNATIVAS:
            return   # dissertativa (ou tipo ainda inválido): alternativas não são exigidas

        preenchidas = 0
        corretas = 0
        for form in self.forms:
            if not hasattr(form, 'cleaned_data') or not form.cleaned_data:
                continue                       # alternativa extra deixada em branco
            if form.cleaned_data.get('DELETE'):
                continue
            tem_texto = bool((form.cleaned_data.get('texto') or '').strip())
            tem_imagem = bool(form.cleaned_data.get('imagem'))
            if not tem_texto and not tem_imagem:
                if form.has_changed():
                    form.add_error('texto', "Escreva o texto da alternativa (ou envie uma imagem), ou marque \"Remover\".")
                continue
            preenchidas += 1
            if form.cleaned_data.get('correta'):
                corretas += 1

        minimo = MINIMO_ALTERNATIVAS[self.tipo]
        if preenchidas > MAXIMO_ALTERNATIVAS:
            raise forms.ValidationError(
                f"Uma questão pode ter no máximo {MAXIMO_ALTERNATIVAS} alternativas, mas ficou com {preenchidas}. "
                "Marque \"Remover\" nas excedentes."
            )
        if preenchidas < minimo:
            raise forms.ValidationError(
                f"A questão precisa de pelo menos {minimo} alternativas, mas ficou com {preenchidas}. "
                "Preencha mais alternativas ou desmarque \"Remover\" nas que foram excluídas."
            )
        if self.tipo == 'CERTO_ERRADO' and preenchidas > 2:
            raise forms.ValidationError("Questões de Certo ou Errado devem ter exatamente 2 alternativas.")
        if corretas == 0:
            raise forms.ValidationError("Marque qual alternativa é a correta.")
        if corretas > 1:
            raise forms.ValidationError(f"Há {corretas} alternativas marcadas como corretas. Marque apenas uma.")


AlternativaFormSet = inlineformset_factory(
    Questao,
    Alternativa,
    formset=BaseAlternativaFormSet,
    fields=['texto', 'imagem', 'correta'],
    extra=MAXIMO_ALTERNATIVAS,      # numa questão nova, 5 cartões em branco
    max_num=MAXIMO_ALTERNATIVAS,    # na edição, só completa até 5 (nunca mostra um 6º cartão)
    validate_max=True,              # e recusa envios com mais de 5
    can_delete=True,
    widgets={
        'texto': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Texto da alternativa...'}),
    }
)


class CorrecaoDissertativaForm(forms.Form):
    """Nota (0 até o valor da questão no questionário) e comentário do professor para uma dissertativa."""
    nota = forms.DecimalField(
        label="Nota do aluno nesta questão", max_digits=5, decimal_places=2, min_value=0,
        widget=forms.NumberInput(attrs={'class': 'form-control form-control-lg', 'step': '0.01', 'min': '0'}),
    )
    comentario = forms.CharField(
        label="Comentário para o aluno", required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 5,
                                     'placeholder': 'Ex.: Boa explicação do conceito, mas faltou citar um exemplo.'}),
    )

    def __init__(self, *args, valor_maximo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.valor_maximo = valor_maximo
        if valor_maximo is not None:
            self.fields['nota'].max_value = valor_maximo
            self.fields['nota'].validators.append(MaxValueValidator(valor_maximo))
            self.fields['nota'].widget.attrs['max'] = str(valor_maximo)
