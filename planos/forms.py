# Path: planos/forms.py
import datetime

from django import forms
from django.forms import inlineformset_factory

from academico.models import Disciplina, Turma

from .models import DIAS_SEMANA, DiaSemAula, EtapaPlano, HabilidadeBNCC, HorarioAula, Periodo, PlanoAula, RecursoPlano

ANOS_SERIES = ['1º ano', '2º ano', '3º ano', '4º ano', '5º ano', '6º ano', '7º ano', '8º ano', '9º ano',
               '1ª série EM', '2ª série EM', '3ª série EM', 'Técnico / subsequente', 'Superior', 'EJA']
EXTENSOES_APOIO = ('.txt', '.md', '.docx')
LIMITE_APOIO = 2 * 1024 * 1024


def _do_professor(form, user):
    form.fields['disciplina'].queryset = Disciplina.objects.filter(professor=user).order_by('nome')
    if 'turma' in form.fields:
        form.fields['turma'].queryset = Turma.objects.filter(professor=user).select_related('instituicao').order_by('-ano', 'nome')
        form.fields['turma'].required = False
        form.fields['turma'].empty_label = '— sem turma (plano da biblioteca) —'


def _habilidades_field(user):
    return forms.ModelMultipleChoiceField(queryset=HabilidadeBNCC.visiveis(user), required=False,
                                          widget=forms.MultipleHiddenInput, label='Habilidades BNCC')


def ler_texto_apoio(arquivo):
    """Texto de um anexo .txt/.md/.docx (ValidationError se não der para ler)."""
    if not arquivo:
        return ''
    nome = arquivo.name.lower()
    if not nome.endswith(EXTENSOES_APOIO):
        raise forms.ValidationError('Envie um arquivo .txt, .md ou .docx (ou cole o texto no campo).')
    if arquivo.size > LIMITE_APOIO:
        raise forms.ValidationError('O anexo pode ter até 2 MB.')
    dados = arquivo.read()
    if nome.endswith('.docx'):
        import io
        import re
        import zipfile
        try:
            with zipfile.ZipFile(io.BytesIO(dados)) as z:
                xml = z.read('word/document.xml').decode('utf-8', 'ignore')
        except (zipfile.BadZipFile, KeyError):
            raise forms.ValidationError('Não consegui abrir este .docx.')
        xml = re.sub(r'</w:p>', '\n', xml)
        return re.sub(r'<[^>]+>', '', xml)
    for cod in ('utf-8', 'latin-1'):
        try:
            return dados.decode(cod)
        except UnicodeDecodeError:
            continue
    return ''


class AssistenteForm(forms.Form):
    """Passo 3: criação assistida (tema + BNCC + opcionais) -> rascunho do plano."""
    disciplina = forms.ModelChoiceField(queryset=Disciplina.objects.none(), label='Disciplina')
    turma = forms.ModelChoiceField(queryset=Turma.objects.none(), label='Turma', required=False)
    tema = forms.CharField(label='Tema da aula', max_length=200,
                           widget=forms.TextInput(attrs={'placeholder': 'Ex.: Modelo OSI e suas camadas'}))
    ano_serie = forms.CharField(label='Ano/série', max_length=40, required=False,
                                widget=forms.TextInput(attrs={'list': 'pl-anos'}))
    data = forms.DateField(label='Data', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    duracao_min = forms.IntegerField(label='Minutos por aula', min_value=10, max_value=600, initial=50)
    quantidade_aulas = forms.IntegerField(label='Aulas (blocos)', min_value=1, max_value=10, initial=1)
    metodologia = forms.ChoiceField(label='Metodologia', required=False,
                                    choices=[('', 'Sugerir a mais adequada')] + PlanoAula.METODOLOGIAS)
    texto_apoio = forms.CharField(label='Texto de apoio (opcional)', required=False,
                                  widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'Cole um trecho do livro, da ementa ou da apostila.'}))
    anexo = forms.FileField(label='Ou anexe um arquivo (.txt, .md, .docx)', required=False)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        _do_professor(self, user)
        self.fields['turma'].empty_label = '— sem turma —'
        self.fields['habilidades'] = _habilidades_field(user)

    def clean(self):
        dados = super().clean()
        turma, disciplina = dados.get('turma'), dados.get('disciplina')
        if turma and disciplina and not turma.disciplinas.filter(pk=disciplina.pk).exists():
            self.add_error('turma', 'Esta turma não tem a disciplina escolhida (vincule em Turmas).')
        try:
            anexo = ler_texto_apoio(dados.get('anexo'))
        except forms.ValidationError as erro:
            self.add_error('anexo', erro)
            anexo = ''
        dados['apoio'] = '\n\n'.join(t for t in (dados.get('texto_apoio', ''), anexo) if t.strip())[:20000]
        return dados


class PlanoForm(forms.ModelForm):
    class Meta:
        model = PlanoAula
        fields = ['titulo', 'disciplina', 'turma', 'ano_serie', 'data', 'horario', 'duracao_min', 'quantidade_aulas',
                  'metodologia', 'habilidades', 'objetivos', 'atividades_sugeridas', 'topicos_slides',
                  'avaliacao_criterios', 'avaliacao_instrumentos', 'situacao', 'obs_funcionou', 'obs_duvidas', 'obs_ajustes']
        widgets = {
            'data': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'horario': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'ano_serie': forms.TextInput(attrs={'list': 'pl-anos'}),
            'objetivos': forms.Textarea(attrs={'rows': 4}),
            'atividades_sugeridas': forms.Textarea(attrs={'rows': 4}),
            'topicos_slides': forms.Textarea(attrs={'rows': 4}),
            'avaliacao_criterios': forms.Textarea(attrs={'rows': 3}),
            'avaliacao_instrumentos': forms.Textarea(attrs={'rows': 3}),
            'obs_funcionou': forms.Textarea(attrs={'rows': 2}),
            'obs_duvidas': forms.Textarea(attrs={'rows': 2}),
            'obs_ajustes': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        _do_professor(self, user)
        self.fields['habilidades'] = _habilidades_field(user)
        self.fields['metodologia'].choices = [('', '— escolha —')] + PlanoAula.METODOLOGIAS
        for nome in ('duracao_min', 'quantidade_aulas'):
            self.fields[nome].widget.attrs.update({'min': 1, 'max': 600 if nome == 'duracao_min' else 10})

    def clean(self):
        dados = super().clean()
        turma, disciplina = dados.get('turma'), dados.get('disciplina')
        if turma and disciplina and not turma.disciplinas.filter(pk=disciplina.pk).exists():
            self.add_error('turma', 'Esta turma não tem a disciplina escolhida (vincule em Turmas).')
        return dados


class ObservacoesForm(forms.ModelForm):
    class Meta:
        model = PlanoAula
        fields = ['obs_funcionou', 'obs_duvidas', 'obs_ajustes']
        widgets = {c: forms.Textarea(attrs={'rows': 2}) for c in fields}


class EtapaForm(forms.ModelForm):
    class Meta:
        model = EtapaPlano
        fields = ['ordem', 'tipo', 'titulo', 'minutos', 'descricao', 'concluida']
        widgets = {'ordem': forms.HiddenInput(attrs={'data-ordem': ''}),
                   'descricao': forms.Textarea(attrs={'rows': 2}),
                   'minutos': forms.NumberInput(attrs={'min': 1, 'max': 600, 'data-minutos': ''})}


class RecursoForm(forms.ModelForm):
    class Meta:
        model = RecursoPlano
        fields = ['ordem', 'tipo', 'titulo', 'url', 'observacao']
        widgets = {'ordem': forms.HiddenInput(attrs={'data-ordem': ''}),
                   'url': forms.URLInput(attrs={'placeholder': 'https://'})}


EtapaFormSet = inlineformset_factory(PlanoAula, EtapaPlano, form=EtapaForm, extra=0, can_delete=True, max_num=30)
RecursoFormSet = inlineformset_factory(PlanoAula, RecursoPlano, form=RecursoForm, extra=0, can_delete=True, max_num=40)


class HorarioForm(forms.ModelForm):
    class Meta:
        model = HorarioAula
        fields = ['turma', 'disciplina', 'dia_semana', 'hora_inicio', 'aulas', 'duracao_min']
        widgets = {'hora_inicio': forms.TimeInput(attrs={'type': 'time'})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        _do_professor(self, user)
        self.fields['turma'].required = True
        self.fields['turma'].empty_label = None
        self.fields['aulas'].widget.attrs.update({'min': 1, 'max': 6})
        self.fields['duracao_min'].widget.attrs.update({'min': 10, 'max': 240})

    def clean(self):
        dados = super().clean()
        turma, disciplina = dados.get('turma'), dados.get('disciplina')
        if turma and disciplina and not turma.disciplinas.filter(pk=disciplina.pk).exists():
            self.add_error('disciplina', 'Esta turma não tem a disciplina escolhida (vincule em Turmas).')
        return dados


class DiaSemAulaForm(forms.ModelForm):
    empurrar = forms.BooleanField(label='Passar as aulas planejadas deste dia (e as seguintes) para as próximas aulas',
                                  required=False, initial=True)

    class Meta:
        model = DiaSemAula
        fields = ['data', 'motivo', 'turma']
        widgets = {'data': forms.DateInput(attrs={'type': 'date'}),
                   'motivo': forms.TextInput(attrs={'placeholder': 'Feriado, conselho de classe, evento...'})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['turma'].queryset = Turma.objects.filter(professor=user).order_by('-ano', 'nome')
        self.fields['turma'].required = False
        self.fields['turma'].empty_label = 'Todas as turmas'


class PeriodoForm(forms.Form):
    """Passo 2: aula avulsa, semana ou bimestre."""
    tipo = forms.ChoiceField(label='O que planejar', choices=Periodo.TIPOS, initial='SEMANA', widget=forms.RadioSelect)
    disciplina = forms.ModelChoiceField(queryset=Disciplina.objects.none(), label='Disciplina')
    turma = forms.ModelChoiceField(queryset=Turma.objects.none(), label='Turma', required=False)
    inicio = forms.DateField(label='A partir de', widget=forms.DateInput(attrs={'type': 'date'}))
    fim = forms.DateField(label='Até', required=False, widget=forms.DateInput(attrs={'type': 'date'}),
                          help_text='Vazio: a semana do início (ou ~2 meses no bimestre).')
    dias_semana = forms.TypedMultipleChoiceField(label='Dias de aula', choices=DIAS_SEMANA, coerce=int, required=False,
                                                 widget=forms.CheckboxSelectMultiple,
                                                 help_text='Vazio: usa os horários cadastrados da turma.')
    tema = forms.CharField(label='Tema geral / unidade', max_length=200)
    temas = forms.CharField(label='Tema de cada aula (opcional, um por linha)', required=False,
                            widget=forms.Textarea(attrs={'rows': 5, 'placeholder': 'Aula 1: Introdução\nAula 2: ...'}))
    ano_serie = forms.CharField(label='Ano/série', max_length=40, required=False, widget=forms.TextInput(attrs={'list': 'pl-anos'}))
    metodologia = forms.ChoiceField(label='Metodologia', required=False,
                                    choices=[('', 'Aula expositiva dialogada (padrão)')] + PlanoAula.METODOLOGIAS)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        _do_professor(self, user)
        self.fields['turma'].empty_label = '— sem turma —'
        self.fields['habilidades'] = _habilidades_field(user)

    def clean(self):
        dados = super().clean()
        from .servicos import fim_do_tipo
        inicio, tipo = dados.get('inicio'), dados.get('tipo')
        if inicio and tipo:
            fim = dados.get('fim') or fim_do_tipo(tipo, inicio)
            if fim < inicio:
                self.add_error('fim', 'O fim precisa ser depois do início.')
            elif (fim - inicio) > datetime.timedelta(days=200):
                self.add_error('fim', 'Planeje no máximo 200 dias de uma vez.')
            dados['fim'] = fim
        turma, disciplina = dados.get('turma'), dados.get('disciplina')
        if turma and disciplina and not turma.disciplinas.filter(pk=disciplina.pk).exists():
            self.add_error('turma', 'Esta turma não tem a disciplina escolhida (vincule em Turmas).')
        if tipo != 'AULA' and not turma and not dados.get('dias_semana'):
            self.add_error('dias_semana', 'Sem turma, marque os dias de aula.')
        return dados


class HabilidadeForm(forms.ModelForm):
    class Meta:
        model = HabilidadeBNCC
        fields = ['codigo', 'tipo', 'etapa', 'componente', 'anos', 'descricao']
        widgets = {'descricao': forms.Textarea(attrs={'rows': 3}),
                   'codigo': forms.TextInput(attrs={'placeholder': 'Ex.: EF06MA01', 'style': 'text-transform: uppercase'})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_codigo(self):
        codigo = self.cleaned_data['codigo'].strip().upper().replace(' ', '')
        repetido = HabilidadeBNCC.objects.filter(professor=self.user, codigo=codigo).exclude(pk=self.instance.pk)
        if repetido.exists():
            raise forms.ValidationError('Você já cadastrou este código.')
        return codigo


class ImportarBNCCForm(forms.Form):
    texto = forms.CharField(label='Cole os códigos, um por linha', widget=forms.Textarea(attrs={
        'rows': 6, 'spellcheck': 'false',
        'placeholder': 'EF06MA02 ; Reconhecer o sistema de numeração decimal...\nEM13MAT101 - Interpretar criticamente...'}))
