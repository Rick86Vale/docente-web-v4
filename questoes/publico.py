# Path: questoes/publico.py
"""
Questionário por link, para quem NÃO tem cadastro (rotas /q/<token>/...).

- Nenhuma view aqui exige login, e nenhuma cria usuário: o respondente digita o nome
  (e, se quiser, uma identificação em texto livre) e a tentativa fica com aluno=None.
- A tentativa do navegador fica na sessão do servidor (só o id; o visitante não consegue trocar).
  Reabrir o link retoma a prova ou mostra o resultado. Limpar os cookies permite uma nova
  tentativa com outro nome: sem cadastro não há como identificar a pessoa.
- As regras da prova são as mesmas dos alunos (questoes.views._fluxo_prova): período,
  duração, tolerância no envio, 2 acessos, ordem aleatória fixa, infrações e nota no servidor.
- Isolamento: as telas usam modo_visitante (sem o menu do sistema) e só estas rotas aceitam
  o visitante; todo o resto do sistema continua exigindo login.
"""
import uuid

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import InfracaoQuestionario, Questionario, TentativaQuestionario
from .views import (_contexto_resultado, _contexto_revisao, _fluxo_prova, _nova_semente,
                    _responder_infracao, _tela_bloqueio, DESCONTO_POR_INFRACAO)

CHAVE_SESSAO = 'questionarios_por_link'   # {id do questionário: id da tentativa}
CONTEXTO = {'modo_visitante': True}


class EntradaVisitanteForm(forms.Form):
    nome = forms.CharField(label="Seu nome completo", min_length=3, max_length=120,
                           widget=forms.TextInput(attrs={'autocomplete': 'name', 'autofocus': True,
                                                         'placeholder': 'Ex.: Maria da Silva'}))
    identificacao = forms.CharField(label="Matrícula ou turma (opcional)", required=False, max_length=120,
                                    widget=forms.TextInput(attrs={'autocomplete': 'off',
                                                                  'placeholder': 'Ex.: 2026101 ou 1º ano B'}))

    def clean_nome(self):
        nome = " ".join(self.cleaned_data['nome'].split())
        if len(nome) < 3:
            raise forms.ValidationError("Digite o seu nome.")
        return nome

    def clean_identificacao(self):
        return " ".join(self.cleaned_data.get('identificacao', '').split())


def _questionario(token):
    return get_object_or_404(Questionario, token_link=token, acesso_link=True)


def _tentativa_da_sessao(request, questionario):
    pk = request.session.get(CHAVE_SESSAO, {}).get(str(questionario.pk))
    if not pk:
        return None
    return TentativaQuestionario.objects.filter(pk=pk, questionario=questionario, aluno__isnull=True).first()


def _guardar_na_sessao(request, questionario, tentativa):
    tentativas = request.session.get(CHAVE_SESSAO, {})
    tentativas[str(questionario.pk)] = tentativa.pk
    request.session[CHAVE_SESSAO] = tentativas


def _ctx(token, **extra):
    return {**CONTEXTO, 'token_link': token, **extra}


def entrar(request, token):
    """Página do link: apresenta o questionário, pede o nome e abre a tentativa."""
    questionario = _questionario(token)
    tentativa = _tentativa_da_sessao(request, questionario)
    if tentativa and tentativa.finalizado:
        return redirect('questionario_link_resultado', token=token)

    situacao = questionario.situacao()
    if not tentativa and situacao != 'aberto':
        return _tela_bloqueio(request, questionario, 'antes' if situacao == 'antes' else 'depois', extra=_ctx(token))

    bloqueada = bool(tentativa and tentativa.tentativas_iniciadas >= 2)
    form = EntradaVisitanteForm(request.POST or None)
    if request.method == 'POST' and not tentativa and form.is_valid():
        tentativa = TentativaQuestionario.objects.create(
            questionario=questionario, aluno=None, uuid=uuid.uuid4(),
            nome_visitante=form.cleaned_data['nome'], identificacao_visitante=form.cleaned_data['identificacao'],
            tentativas_iniciadas=0, semente=_nova_semente(),   # o cronômetro começa ao abrir a prova
        )
        _guardar_na_sessao(request, questionario, tentativa)
        return redirect('questionario_link_responder', token=token)

    return render(request, 'questoes/link_entrada.html', _ctx(
        token, questionario=questionario, form=form, tentativa=tentativa, bloqueada=bloqueada,
        total_questoes=questionario.questoes.count(), desconto_por_infracao=DESCONTO_POR_INFRACAO))


def responder(request, token):
    questionario = _questionario(token)
    tentativa = _tentativa_da_sessao(request, questionario)
    if not tentativa:
        return redirect('questionario_link', token=token)
    if tentativa.finalizado:
        return redirect('questionario_link_resultado', token=token)
    return _fluxo_prova(request, questionario, tentativa, lambda agora: tentativa,
                        url_resultado=reverse('questionario_link_resultado', args=[token]),
                        url_saida=reverse('questionario_link', args=[token]),
                        extra=_ctx(token))


@require_POST
def infracao(request, token):
    questionario = _questionario(token)
    tipo = request.POST.get('tipo')
    if tipo not in dict(InfracaoQuestionario.TIPOS):
        from django.http import JsonResponse
        return JsonResponse({'erro': 'tipo inválido'}, status=400)
    tentativa = _tentativa_da_sessao(request, questionario)
    return _responder_infracao(tentativa if tentativa and not tentativa.finalizado else None, tipo,
                              request.POST.get('questao'))


def resultado(request, token):
    """A mesma tela de resultado dos alunos."""
    questionario = _questionario(token)
    tentativa = _tentativa_da_sessao(request, questionario)
    if not tentativa or not tentativa.finalizado:
        return redirect('questionario_link', token=token)
    return render(request, 'questoes/aluno_resultado_questionario.html',
                  {**_contexto_resultado(questionario, tentativa), **_ctx(token)})


def revisar(request, token):
    """Revisão com gabarito, só se o professor liberou (mesma regra dos alunos)."""
    questionario = _questionario(token)
    tentativa = _tentativa_da_sessao(request, questionario)
    if not tentativa or not tentativa.finalizado:
        return redirect('questionario_link', token=token)
    if not questionario.liberar_revisao:
        messages.info(request, "A revisão detalhada (com gabarito) ainda não foi liberada pelo professor. Abaixo está o seu resultado.")
        return redirect('questionario_link_resultado', token=token)
    return render(request, 'questoes/aluno_revisar_questionario.html',
                  {**_contexto_revisao(questionario, tentativa), **_ctx(token)})
