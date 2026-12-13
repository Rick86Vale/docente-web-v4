# provas/views.py
import json
import random

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Count, Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from academico.models import Aula, Disciplina, Instituicao
from questoes.models import Alternativa
from questoes.forms import rotulos_de_capitulos
from questoes.models import Questao
from questoes.views import eh_professor

from . import geracao
from .models import ItemVersao, Prova, VersaoProva

so_professor = user_passes_test(eh_professor, login_url='login')


def _inteiro(valor, padrao=0):
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return padrao


LAYOUTS = ('padrao', 'duas', 'grande', 'extragrande')


def _layout(request):
    """Layout da folha: padrao, duas (duas colunas) grande (letra grande) ou extragrande (letra extragrande). Vem da URL."""
    valor = request.GET.get('layout')
    return valor if valor in LAYOUTS else 'padrao'


def _prova_do_professor(request, uuid):
    return get_object_or_404(Prova, uuid=uuid, criador=request.user)


@login_required
@so_professor
def listar_provas(request):
    provas = (Prova.objects.filter(criador=request.user)
              .prefetch_related('disciplinas').annotate(n_banco=Count('questoes', distinct=True)))
    return render(request, 'provas/listar.html', {'provas': provas})


@login_required
@so_professor
def criar_prova(request):
    disciplinas = list(Disciplina.objects.filter(professor=request.user).order_by('nome'))
    ids_disciplinas = {d.pk for d in disciplinas}
    ultima = Prova.objects.filter(criador=request.user).order_by('-criada_em').first()
    dados = {'titulo': '', 'instrucoes': '', 'total': 10, 'diferentes': 3, 'versoes': 2,
             'instituicao': ultima.instituicao if ultima else '',
             'curso': ultima.curso if ultima else '',
             'disciplina_cabecalho': '',
             'professor_nome': request.user.get_full_name() or request.user.username,
             'modo_variacao': Prova.MODO_ORDEM, 'modo_quantidade': Prova.QTD_EXATA,
             'embaralhar_questoes': True, 'embaralhar_alternativas': True}
    disciplinas_marcadas = set()
    selecionadas = set()

    if request.method == 'POST':
        p = request.POST
        dados = {
            'titulo': (p.get('titulo') or '').strip()[:200],
            'instrucoes': (p.get('instrucoes') or '').strip(),
            'instituicao': (p.get('instituicao') or '').strip()[:200],
            'curso': (p.get('curso') or '').strip()[:200],
            'disciplina_cabecalho': (p.get('disciplina_cabecalho') or '').strip()[:200],
            'professor_nome': (p.get('professor_nome') or '').strip()[:200],
            'total': _inteiro(p.get('total')),
            'diferentes': _inteiro(p.get('diferentes')),
            'versoes': _inteiro(p.get('versoes'), 1),
            'modo_variacao': p.get('modo_variacao') if p.get('modo_variacao') in dict(Prova.MODOS_VARIACAO) else Prova.MODO_ORDEM,
            'modo_quantidade': p.get('modo_quantidade') if p.get('modo_quantidade') in dict(Prova.MODOS_QUANTIDADE) else Prova.QTD_EXATA,
            'embaralhar_questoes': bool(p.get('embaralhar_questoes')),
            'embaralhar_alternativas': bool(p.get('embaralhar_alternativas')),
        }
        disciplinas_marcadas = {_inteiro(i) for i in p.getlist('disciplinas')} & ids_disciplinas
        ids = {_inteiro(i) for i in p.getlist('questoes')}
        banco = list(Questao.objects.filter(pk__in=ids, criador=request.user, disciplina_id__in=disciplinas_marcadas))
        selecionadas = {q.pk for q in banco}

        erros = []
        for campo, nome in [('instituicao', 'a instituição'), ('curso', 'o curso'),
                            ('disciplina_cabecalho', 'a disciplina'), ('professor_nome', 'o(a) professor(a)')]:
            if not dados[campo]:
                erros.append(f"Cabeçalho: informe {nome}.")
        if not dados['titulo']:
            erros.append("Informe o título da prova.")
        if not disciplinas_marcadas:
            erros.append("Escolha ao menos uma disciplina.")
        erros += geracao.validar_configuracao(
            dados['total'], dados['diferentes'], dados['versoes'], dados['modo_variacao'], dados['modo_quantidade'],
            dados['embaralhar_questoes'], dados['embaralhar_alternativas'], len(banco))
        if erros:
            for e in erros:
                messages.error(request, e)
        else:
            with transaction.atomic():
                prova = Prova.objects.create(
                    titulo=dados['titulo'], instrucoes=dados['instrucoes'], criador=request.user,
                    instituicao=dados['instituicao'], curso=dados['curso'],
                    disciplina_cabecalho=dados['disciplina_cabecalho'], professor_nome=dados['professor_nome'],
                    modo_quantidade=dados['modo_quantidade'], total_questoes=dados['total'],
                    questoes_diferentes=dados['diferentes'] if dados['modo_quantidade'] == Prova.QTD_BASE else 0,
                    num_versoes=dados['versoes'], modo_variacao=dados['modo_variacao'],
                    embaralhar_questoes=dados['embaralhar_questoes'],
                    embaralhar_alternativas=dados['embaralhar_alternativas'],
                    semente=random.SystemRandom().randrange(1, 10 ** 12))
                prova.disciplinas.set(disciplinas_marcadas)
                prova.questoes.set(banco)
                geracao.gerar_versoes(prova)
            messages.success(request, f"Prova {prova.codigo} criada com {prova.num_versoes} "
                                      f"vers{'ões' if prova.num_versoes > 1 else 'ão'}.")
            return redirect('provas:detalhe', uuid=prova.uuid)
    else:
        inicial = request.GET.get('disciplina')
        if len(disciplinas) == 1:
            disciplinas_marcadas = {disciplinas[0].pk}
        elif inicial and _inteiro(inicial) in ids_disciplinas:
            disciplinas_marcadas = {_inteiro(inicial)}

    questoes = (Questao.objects.filter(criador=request.user, disciplina_id__in=ids_disciplinas)
                .select_related('disciplina', 'aula')
                .prefetch_related(Prefetch('alternativas', queryset=Alternativa.objects.order_by('pk')))
                .order_by('disciplina__nome', 'aula__ordem', 'identificador'))
    aulas = Aula.objects.filter(disciplina_id__in=ids_disciplinas).order_by('disciplina_id', 'ordem', 'pk')
    rotulos = rotulos_de_capitulos(aulas)
    return render(request, 'provas/criar.html', {
        'disciplinas': disciplinas, 'questoes': questoes, 'dados': dados,
        'capitulos': [{'pk': a.pk, 'disciplina_id': a.disciplina_id, 'rotulo': rotulos[a.pk]} for a in aulas],
        'rotulos': rotulos, 'disciplinas_marcadas': disciplinas_marcadas, 'selecionadas': selecionadas,
        'tipos': Questao.TIPO_CHOICES, 'enviado': request.method == 'POST',
        'sugestoes_instituicao': sorted({*Instituicao.objects.filter(professor=request.user).values_list('nome', flat=True),
                                         *Prova.objects.filter(criador=request.user).exclude(instituicao='').values_list('instituicao', flat=True)}),
        'sugestoes_curso': sorted(set(Prova.objects.filter(criador=request.user).exclude(curso='').values_list('curso', flat=True))),
    })


@login_required
@so_professor
def detalhe_prova(request, uuid):
    prova = _prova_do_professor(request, uuid)
    versoes = list(prova.versoes.all())
    numero = _inteiro(request.GET.get('v'), 1)
    atual = next((v for v in versoes if v.numero == numero), versoes[0] if versoes else None)
    itens = geracao.montar_versao(atual) if atual else []
    rotulos = rotulos_de_capitulos(Aula.objects.filter(disciplina__in=prova.disciplinas.all())
                                   .order_by('disciplina_id', 'ordem', 'pk'))
    for item in itens:
        item.capitulo = rotulos.get(item.questao.aula_id) if item.questao and item.questao.aula_id else ''
    livres = prova.questoes.count() - len(geracao.questoes_em_uso(prova))
    return render(request, 'provas/detalhe.html', {
        'prova': prova, 'versoes': versoes, 'atual': atual, 'itens': itens, 'livres': livres,
        'disciplinas': prova.disciplinas.order_by('nome'),
    })


@login_required
@so_professor
@require_POST
def acao_item(request, uuid, item_id):
    prova = _prova_do_professor(request, uuid)
    item = get_object_or_404(ItemVersao.objects.select_related('versao__prova', 'questao'), pk=item_id, versao__prova=prova)
    acao = request.POST.get('acao')
    if acao == 'trocar':
        antiga = item.identificador_questao
        nova = geracao.trocar_questao(item)
        if nova is None:
            messages.warning(request, "Não há questões livres no banco desta prova para fazer a troca. "
                                      "Todas já estão em uso em alguma versão.")
        elif item.comum:
            messages.success(request, f"{antiga} trocada por {nova.identificador} em todas as versões (base comum).")
        else:
            messages.success(request, f"{antiga} trocada por {nova.identificador} na versão {item.versao.codigo}.")
    elif acao in ('subir', 'descer'):
        geracao.mover_item(item, -1 if acao == 'subir' else 1)
    return redirect(f"{prova_url(prova)}?v={item.versao.numero}#item-{item.pk}")


def prova_url(prova):
    from django.urls import reverse
    return reverse('provas:detalhe', args=[prova.uuid])


@login_required
@so_professor
@require_POST
def reordenar_versao(request, uuid):
    """Recebe {"ordem": [ids dos itens]} do arrastar e soltar da tela de detalhe."""
    versao = get_object_or_404(VersaoProva, uuid=uuid, prova__criador=request.user)
    try:
        ids = [int(i) for i in json.loads(request.body or b'{}').get('ordem', [])]
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'ok': False, 'erro': 'Ordem inválida.'}, status=400)
    if not geracao.reordenar_versao(versao, ids):
        return JsonResponse({'ok': False, 'erro': 'A lista não corresponde às questões desta versão. Recarregue a página.'}, status=400)
    return JsonResponse({'ok': True})


@login_required
@so_professor
@require_POST
def regerar_prova(request, uuid):
    prova = _prova_do_professor(request, uuid)
    prova.semente = random.SystemRandom().randrange(1, 10 ** 12)
    prova.save(update_fields=['semente', 'atualizada_em'])
    geracao.gerar_versoes(prova)
    messages.success(request, f"Versões de {prova.codigo} geradas novamente (novo sorteio de questões e ordens).")
    return redirect('provas:detalhe', uuid=prova.uuid)


@login_required
@so_professor
@require_POST
def excluir_prova(request, uuid):
    prova = _prova_do_professor(request, uuid)
    codigo = prova.codigo
    prova.delete()
    messages.success(request, f"Prova {codigo} excluída. As questões continuam no banco.")
    return redirect('provas:listar')


@login_required
@so_professor
def imprimir_versao(request, uuid):
    versao = get_object_or_404(VersaoProva.objects.select_related('prova'), uuid=uuid, prova__criador=request.user)
    return render(request, 'provas/imprimir.html', {
        'prova': versao.prova, 'versao': versao, 'itens': geracao.montar_versao(versao),
        'com_gabarito': request.GET.get('gabarito') == '1', 'gerada_em': timezone.localtime(),
        'layout': _layout(request),
    })


@login_required
@so_professor
def imprimir_todas(request, uuid):
    """Todas as versões num único documento, separadas por uma página em branco (só com rodapé)."""
    prova = _prova_do_professor(request, uuid)
    versoes = list(prova.versoes.all())
    for v in versoes:
        v.itens_montados = geracao.montar_versao(v)
    return render(request, 'provas/imprimir_todas.html', {
        'prova': prova, 'versoes': versoes,
        'com_gabarito': request.GET.get('gabarito') == '1', 'gerada_em': timezone.localtime(),
        'layout': _layout(request),
        'resumo_barra': f"{prova.codigo} · {len(versoes)} versões em sequência, separadas por uma página em branco",
    })


@login_required
@so_professor
def gabarito_prova(request, uuid):
    prova = _prova_do_professor(request, uuid)
    versoes = list(prova.versoes.prefetch_related('itens'))
    linhas = []
    for pos in range(1, prova.total_questoes + 1):
        celulas = []
        for v in versoes:
            item = next((i for i in v.itens.all() if i.posicao == pos), None)
            celulas.append(item)
        linhas.append({'posicao': pos, 'celulas': celulas})
    return render(request, 'provas/gabarito.html', {'prova': prova, 'versoes': versoes, 'linhas': linhas,
                                                    'gerada_em': timezone.localtime()})
