# provas/views.py
import datetime
import json
import random
import uuid as uuid_lib
from decimal import Decimal, InvalidOperation

from django.conf import settings

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from academico.models import Aula, Disciplina, Instituicao
from questoes.models import Alternativa
from questoes.forms import rotulos_de_capitulos
from questoes.models import Questao
from questoes.views import eh_professor

from . import correcao, geracao
from .models import CorrecaoFolha, ItemVersao, Prova, VersaoProva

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


# Folha de resposta: 100 questões em 2 fileiras x 5 blocos de 10 (1-10, 11-20 ... 91-100)
GRADE_RESPOSTA = [[list(range(b * 10 + 1, b * 10 + 11)) for b in range(f * 5, f * 5 + 5)] for f in range(2)]
ALTERNATIVAS_RESPOSTA = 'ABCDE'


def _preparar_versao(versao):
    """Itens montados + contagem por tipo (usada no aviso da folha de resposta)."""
    versao.itens_montados = geracao.montar_versao(versao)
    tipos = [i.questao.tipo for i in versao.itens_montados if i.questao]
    versao.n_multipla = tipos.count('MULTIPLA_ESCOLHA')
    versao.n_certo_errado = tipos.count('CERTO_ERRADO')
    versao.n_dissertativa = tipos.count('DISSERTATIVA')
    versao.n_objetivas = versao.n_multipla + versao.n_certo_errado
    # Letra correta na ordem desta versão (Certo/Errado: A = Certo, B = Errado), para a versão do professor
    respostas = {}
    for item in versao.itens_montados:
        item.indice_correta = next((i for i, a in enumerate(item.alternativas_ordenadas) if a.correta), None)
        if item.indice_correta is not None and item.indice_correta < len(ALTERNATIVAS_RESPOSTA):
            respostas[item.posicao] = item.indice_correta
    versao.grade_preenchida = [[[{'n': n, 'marcas': [respostas.get(n) == i for i in range(len(ALTERNATIVAS_RESPOSTA))]}
                                 for n in bloco] for bloco in fileira] for fileira in GRADE_RESPOSTA]
    return versao


def _contexto_folha(request, prova):
    """Opções da impressão vindas da URL: layout, gabarito=1 (versão do professor), folha=0/1 (Folha de
    Resposta; padrão = configuração da prova), so_folha=1 (só as Folhas de Resposta, sem verso nem questões),
    embed=1 (prévia dentro da etapa 3, sem a barra)."""
    so_folha = request.GET.get('so_folha') == '1'
    folha = '1' if so_folha else request.GET.get('folha')
    params = request.GET.copy()
    for chave in ('imprimir', 'gabarito'):
        params.pop(chave, None)
    url_aluno = '?' + params.urlencode()
    params['gabarito'] = '1'
    return {'grade_resposta': GRADE_RESPOSTA, 'alternativas_resposta': ALTERNATIVAS_RESPOSTA,
            'com_gabarito': request.GET.get('gabarito') == '1', 'gerada_em': timezone.localtime(),
            'layout': _layout(request), 'embed': request.GET.get('embed') == '1',
            'com_folha_resposta': prova.com_folha_resposta if folha not in ('0', '1') else folha == '1',
            'so_folha': so_folha, 'url_aluno': url_aluno, 'url_professor': '?' + params.urlencode()}


def _linhas(valor, padrao=0):
    """Quantidade de linhas de resposta, limitada a 0..Prova.MAX_LINHAS."""
    return max(0, min(Prova.MAX_LINHAS, _inteiro(valor, padrao)))


def _linhas_sugeridas(questao):
    """Sugestão inicial de linhas na criação: dissertativa 5, demais 0 (o professor ajusta cada uma)."""
    return 5 if questao.tipo == 'DISSERTATIVA' else 0


def _prova_do_professor(request, uuid):
    return get_object_or_404(Prova, uuid=uuid, criador=request.user)


@login_required
@so_professor
def listar_provas(request):
    provas = (Prova.objects.filter(criador=request.user)
              .prefetch_related('disciplinas').annotate(n_banco=Count('questoes', distinct=True),
                                                        n_versoes=Count('versoes', distinct=True)))
    from .models import ProvaBackup
    # Logo depois de excluir: a página baixa o arquivo de backup automaticamente
    baixar = request.session.pop('provas_baixar_backup', None)
    url_baixar = reverse('provas:baixar_backup', args=[baixar]) if baixar else ''
    return render(request, 'provas/listar.html', {
        'provas': provas, 'url_baixar_backup': url_baixar,
        'n_backups': ProvaBackup.objects.filter(professor=request.user).count()})


# ===================================================================================
# Etapa 1 — configuração inicial (cabeçalho, disciplinas, tipo, quantidades e versões)
# ===================================================================================
CAMPOS_ESTRUTURA = ('tipo_prova', 'modo_quantidade', 'total_questoes', 'questoes_diferentes', 'num_versoes',
                    'modo_variacao', 'embaralhar_questoes', 'embaralhar_alternativas')


def _disponiveis_por_disciplina(user, ids_disciplinas):
    """{disciplina_id: {tipo: quantidade}} das questões do professor (contador ao vivo da etapa 1)."""
    contagem = {}
    for d, tipo, n in (Questao.objects.filter(criador=user, disciplina_id__in=ids_disciplinas)
                       .values_list('disciplina_id', 'tipo').annotate(n=Count('pk'))):
        contagem.setdefault(d, {})[tipo] = n
    return contagem


def _dados_da_prova(prova):
    return {
        'titulo': prova.titulo, 'instrucoes': prova.instrucoes, 'instituicao': prova.instituicao, 'curso': prova.curso,
        'disciplina_cabecalho': prova.disciplina_cabecalho, 'professor_nome': prova.professor_nome,
        'turma': prova.turma, 'data_aplicacao': prova.data_aplicacao.isoformat() if prova.data_aplicacao else '',
        'tipo_prova': prova.tipo_prova, 'total': prova.total_questoes, 'diferentes': prova.questoes_diferentes or 3,
        'versoes': prova.num_versoes, 'modo_variacao': prova.modo_variacao, 'modo_quantidade': prova.modo_quantidade,
        'embaralhar_questoes': prova.embaralhar_questoes, 'embaralhar_alternativas': prova.embaralhar_alternativas,
    }


def _etapa1(request, prova=None):
    disciplinas = list(Disciplina.objects.filter(professor=request.user).order_by('nome'))
    ids_disciplinas = {d.pk for d in disciplinas}
    if prova is not None:
        dados = _dados_da_prova(prova)
        disciplinas_marcadas = set(prova.disciplinas.values_list('pk', flat=True))
    else:
        ultima = Prova.objects.filter(criador=request.user).order_by('-criada_em').first()
        dados = {'titulo': '', 'instrucoes': '', 'total': 10, 'diferentes': 3, 'versoes': 2,
                 'instituicao': ultima.instituicao if ultima else '', 'curso': ultima.curso if ultima else '',
                 'disciplina_cabecalho': '', 'professor_nome': request.user.get_full_name() or request.user.username,
                 'turma': '', 'data_aplicacao': '', 'tipo_prova': Prova.TIPO_OBJETIVA,
                 'modo_variacao': Prova.MODO_ORDEM, 'modo_quantidade': Prova.QTD_EXATA,
                 'embaralhar_questoes': True, 'embaralhar_alternativas': True}
        disciplinas_marcadas = set()
        inicial = _inteiro(request.GET.get('disciplina'))
        if len(disciplinas) == 1:
            disciplinas_marcadas = {disciplinas[0].pk}
        elif inicial in ids_disciplinas:
            disciplinas_marcadas = {inicial}

    if request.method == 'POST':
        p = request.POST
        dados = {
            'titulo': (p.get('titulo') or '').strip()[:200],
            'instrucoes': (p.get('instrucoes') or '').strip(),
            'instituicao': (p.get('instituicao') or '').strip()[:200],
            'curso': (p.get('curso') or '').strip()[:200],
            'disciplina_cabecalho': (p.get('disciplina_cabecalho') or '').strip()[:200],
            'professor_nome': (p.get('professor_nome') or '').strip()[:200],
            'turma': (p.get('turma') or '').strip()[:120],
            'data_aplicacao': (p.get('data_aplicacao') or '').strip(),
            'tipo_prova': p.get('tipo_prova') if p.get('tipo_prova') in Prova.TIPOS_QUESTAO else Prova.TIPO_OBJETIVA,
            'total': _inteiro(p.get('total')),
            'diferentes': _inteiro(p.get('diferentes')),
            'versoes': _inteiro(p.get('versoes'), 1),
            'modo_variacao': p.get('modo_variacao') if p.get('modo_variacao') in dict(Prova.MODOS_VARIACAO) else Prova.MODO_ORDEM,
            'modo_quantidade': p.get('modo_quantidade') if p.get('modo_quantidade') in dict(Prova.MODOS_QUANTIDADE) else Prova.QTD_EXATA,
            'embaralhar_questoes': bool(p.get('embaralhar_questoes')),
            'embaralhar_alternativas': bool(p.get('embaralhar_alternativas')),
        }
        disciplinas_marcadas = {_inteiro(i) for i in p.getlist('disciplinas')} & ids_disciplinas
        data = None
        erros = []
        if dados['data_aplicacao']:
            try:
                data = datetime.date.fromisoformat(dados['data_aplicacao'])
            except ValueError:
                erros.append("Data da prova inválida.")
        for campo, nome in [('instituicao', 'a instituição'), ('curso', 'o curso'),
                            ('disciplina_cabecalho', 'a disciplina'), ('professor_nome', 'o(a) professor(a)')]:
            if not dados[campo]:
                erros.append(f"Cabeçalho: informe {nome}.")
        if not dados['titulo']:
            erros.append("Informe o título da prova.")
        if not disciplinas_marcadas:
            erros.append("Escolha ao menos uma disciplina.")
        disponiveis = Questao.objects.filter(criador=request.user, disciplina_id__in=disciplinas_marcadas,
                                             tipo__in=Prova.TIPOS_QUESTAO[dados['tipo_prova']]).count()
        erros += [e.replace("no banco selecionado, mas só há", "dessas disciplinas para este tipo de prova, mas você tem")
                   .replace("Selecione mais questões ou reduza", "Escolha mais disciplinas, outro tipo de prova ou reduza")
                  for e in geracao.validar_configuracao(
                      dados['total'], dados['diferentes'], dados['versoes'], dados['modo_variacao'], dados['modo_quantidade'],
                      dados['embaralhar_questoes'], dados['embaralhar_alternativas'], disponiveis)]
        if erros:
            for e in erros:
                messages.error(request, e)
        else:
            nova = prova is None
            if nova:
                prova = Prova(criador=request.user, semente=random.SystemRandom().randrange(1, 10 ** 12))
            antes = {c: getattr(prova, c) for c in CAMPOS_ESTRUTURA} if not nova else {}
            disciplinas_antes = set() if nova else set(prova.disciplinas.values_list('pk', flat=True))
            for campo in ('titulo', 'instrucoes', 'instituicao', 'curso', 'disciplina_cabecalho', 'professor_nome',
                          'turma', 'tipo_prova', 'modo_quantidade', 'modo_variacao',
                          'embaralhar_questoes', 'embaralhar_alternativas'):
                setattr(prova, campo, dados[campo])
            prova.data_aplicacao = data
            prova.total_questoes = dados['total']
            prova.num_versoes = dados['versoes']
            prova.questoes_diferentes = dados['diferentes'] if dados['modo_quantidade'] == Prova.QTD_BASE else 0
            if nova or antes.get('tipo_prova') != prova.tipo_prova:
                prova.com_folha_resposta = prova.tipo_prova != Prova.TIPO_DISCURSIVA
            mudou = nova or disciplinas_antes != disciplinas_marcadas or any(
                antes[c] != getattr(prova, c) for c in CAMPOS_ESTRUTURA)
            with transaction.atomic():
                prova.save()
                prova.disciplinas.set(disciplinas_marcadas)
                if mudou and not nova:
                    # Estrutura mudou: as versões precisam ser geradas de novo (etapa 2). Questões fora das
                    # disciplinas/tipo novos saem da seleção.
                    prova.versoes.all().delete()
                    fora = prova.questoes.exclude(disciplina_id__in=disciplinas_marcadas, tipo__in=prova.tipos_questao)
                    ids_fora = set(fora.values_list('pk', flat=True))
                    prova.questoes.remove(*ids_fora)
                    prova.ordem_banco = [i for i in (prova.ordem_banco or []) if i not in ids_fora]
                    prova.save(update_fields=['ordem_banco'])
            if nova:
                messages.success(request, f"Prova {prova.codigo} configurada. Agora escolha e ordene as questões.")
            elif mudou:
                messages.warning(request, "Configuração alterada: confirme as questões para gerar as versões novamente.")
            else:
                messages.success(request, "Cabeçalho e configuração salvos.")
            if not mudou and not prova.rascunho:
                return redirect('provas:impressao', uuid=prova.uuid)
            return redirect('provas:questoes', uuid=prova.uuid)

    contagem = _disponiveis_por_disciplina(request.user, ids_disciplinas)
    return render(request, 'provas/etapa1.html', {
        'prova': prova, 'disciplinas': disciplinas, 'dados': dados, 'disciplinas_marcadas': disciplinas_marcadas,
        'contagem_json': json.dumps({str(k): v for k, v in contagem.items()}),
        'tipos_json': json.dumps(Prova.TIPOS_QUESTAO),
        'sugestoes_instituicao': sorted({*Instituicao.objects.filter(professor=request.user).values_list('nome', flat=True),
                                         *Prova.objects.filter(criador=request.user).exclude(instituicao='').values_list('instituicao', flat=True)}),
        'sugestoes_curso': sorted(set(Prova.objects.filter(criador=request.user).exclude(curso='').values_list('curso', flat=True))),
        'sugestoes_turma': sorted(set(Prova.objects.filter(criador=request.user).exclude(turma='').values_list('turma', flat=True))),
        'etapa': 1,
    })


@login_required
@so_professor
def criar_prova(request):
    return _etapa1(request)


@login_required
@so_professor
def configurar_prova(request, uuid):
    return _etapa1(request, _prova_do_professor(request, uuid))


# ===================================================================================
# Etapa 2 — escolha e ordem das questões (gera a prova e as versões)
# ===================================================================================
def _ordem_atual(prova):
    """Ordem inicial da seleção: a gravada na etapa 2; para provas antigas, a ordem da V1 + as demais do banco."""
    if prova.ordem_banco:
        return list(prova.ordem_banco)
    v1 = prova.versoes.filter(numero=1).first()
    ordem = list(v1.itens.exclude(questao__isnull=True).values_list('questao_id', flat=True)) if v1 else []
    return ordem + [q for q in prova.questoes.order_by('pk').values_list('pk', flat=True) if q not in ordem]


@login_required
@so_professor
def escolher_questoes(request, uuid):
    prova = _prova_do_professor(request, uuid)
    permitidas = (Questao.objects.filter(criador=request.user, disciplina__in=prova.disciplinas.all(),
                                         tipo__in=prova.tipos_questao)
                  .select_related('disciplina', 'aula')
                  .prefetch_related(Prefetch('alternativas', queryset=Alternativa.objects.order_by('pk')))
                  .order_by('disciplina__nome', 'aula__ordem', 'identificador'))
    por_id = {q.pk: q for q in permitidas}

    if request.method == 'POST':
        ids, vistos = [], set()
        for i in request.POST.getlist('questoes'):
            i = _inteiro(i)
            if i in por_id and i not in vistos:
                ids.append(i)
                vistos.add(i)
        erros = geracao.validar_configuracao(
            prova.total_questoes, prova.questoes_diferentes, prova.num_versoes, prova.modo_variacao,
            prova.modo_quantidade, prova.embaralhar_questoes, prova.embaralhar_alternativas, len(ids))
        if erros:
            for e in erros:
                messages.error(request, e.replace("no banco selecionado", "selecionadas"))
            ordem_inicial = ids
            linhas_iniciais = {i: _linhas(request.POST.get(f'linhas_{i}'), prova.linhas_da_questao(por_id[i])) for i in ids}
        else:
            with transaction.atomic():
                prova.ordem_banco = ids
                prova.linhas_questoes = {**(prova.linhas_questoes or {}), **{
                    str(i): _linhas(request.POST.get(f'linhas_{i}'), prova.linhas_da_questao(por_id[i])) for i in ids}}
                prova.semente = random.SystemRandom().randrange(1, 10 ** 12)
                prova.save(update_fields=['ordem_banco', 'linhas_questoes', 'semente', 'atualizada_em'])
                prova.questoes.set(ids)
                geracao.gerar_versoes(prova)
            messages.success(request, f"Prova {prova.codigo} gerada com {prova.num_versoes} "
                                      f"vers{'ões' if prova.num_versoes > 1 else 'ão'}. Escolha como imprimir.")
            return redirect('provas:impressao', uuid=prova.uuid)
    else:
        ordem_inicial = [i for i in _ordem_atual(prova) if i in por_id]
        linhas_iniciais = {i: prova.linhas_da_questao(por_id[i]) for i in ordem_inicial}

    questoes = list(permitidas)
    for q in questoes:
        q.linhas_inicial = linhas_iniciais.get(q.pk, prova.linhas_da_questao(q))
    aulas = Aula.objects.filter(disciplina__in=prova.disciplinas.all()).order_by('disciplina_id', 'ordem', 'pk')
    rotulos = rotulos_de_capitulos(aulas)
    tipos_nomes = dict(Questao.TIPO_CHOICES)
    return render(request, 'provas/etapa2.html', {
        'prova': prova, 'questoes': questoes, 'ordem_json': json.dumps(ordem_inicial),
        'linhas_json': json.dumps({str(k): v for k, v in linhas_iniciais.items()}),
        'disciplinas': prova.disciplinas.order_by('nome'),
        'capitulos': [{'pk': a.pk, 'disciplina_id': a.disciplina_id, 'rotulo': rotulos[a.pk]} for a in aulas],
        'tipos': [(t, tipos_nomes[t]) for t in prova.tipos_questao],
        'plano_json': json.dumps({'base': prova.base_comum, 'diferentes': prova.diferentes_efetivo,
                                  'versoes': prova.num_versoes, 'necessarias': prova.questoes_necessarias,
                                  'codigo': prova.codigo}),
        'etapa': 2,
    })


# ===================================================================================
# Etapa 3 — opções de impressão
# ===================================================================================
@login_required
@so_professor
def opcoes_impressao(request, uuid):
    prova = _prova_do_professor(request, uuid)
    if prova.rascunho:
        messages.info(request, "Escolha as questões para gerar a prova antes de imprimir.")
        return redirect('provas:questoes', uuid=prova.uuid)
    versoes = list(prova.versoes.all())
    return render(request, 'provas/etapa3.html', {
        'prova': prova, 'versoes': versoes, 'v_inicial': _inteiro(request.GET.get('v'), 0),
        'etapa': 3, 'n_correcoes': CorrecaoFolha.objects.filter(versao__prova=prova).count(),
    })


@login_required
@so_professor
def detalhe_prova(request, uuid):
    """Gerenciar versões: trocar e reordenar questões dentro de cada versão, linhas, gerar de novo."""
    prova = _prova_do_professor(request, uuid)
    versoes = list(prova.versoes.all())
    if not versoes:
        return redirect('provas:questoes', uuid=prova.uuid)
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
    elif acao == 'linhas' and item.questao_id:
        # Linhas de resposta da questão: vale em todas as versões em que ela aparece
        n = _linhas(request.POST.get('linhas'))
        prova.linhas_questoes = {**(prova.linhas_questoes or {}), str(item.questao_id): n}
        prova.save(update_fields=['linhas_questoes', 'atualizada_em'])
        if 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({'ok': True, 'linhas': n})
        messages.success(request, f"{item.identificador_questao}: {n} linha{'s' if n != 1 else ''} para resposta.")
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
def configurar_impressao(request, uuid):
    """Etapa 3: imprimir ou não a Folha de Resposta (cartão de 100 questões + verso) antes das questões."""
    prova = _prova_do_professor(request, uuid)
    prova.com_folha_resposta = request.POST.get('folha') == '1'
    prova.save(update_fields=['com_folha_resposta', 'atualizada_em'])
    if 'application/json' in request.headers.get('Accept', ''):
        return JsonResponse({'ok': True, 'folha': prova.com_folha_resposta})
    messages.success(request, "Folha de Resposta " + ("incluída na impressão." if prova.com_folha_resposta else "retirada da impressão."))
    return redirect('provas:impressao', uuid=prova.uuid)


@login_required
@so_professor
@require_POST
def regerar_prova(request, uuid):
    prova = _prova_do_professor(request, uuid)
    prova.semente = random.SystemRandom().randrange(1, 10 ** 12)
    prova.save(update_fields=['semente', 'atualizada_em'])
    geracao.gerar_versoes(prova)
    messages.success(request, f"Versões de {prova.codigo} geradas novamente (novo sorteio das ordens).")
    return redirect('provas:detalhe', uuid=prova.uuid)


@xframe_options_sameorigin   # prévia da etapa 3 (iframe no próprio site)
@login_required
@so_professor
def imprimir_versao(request, uuid):
    versao = get_object_or_404(VersaoProva.objects.select_related('prova'), uuid=uuid, prova__criador=request.user)
    _preparar_versao(versao)
    versao.url_leitor = _url_leitor(request, versao)
    versao.url_consulta = _url_consulta(request, versao)
    return render(request, 'provas/imprimir.html', {
        'prova': versao.prova, 'versao': versao, 'itens': versao.itens_montados, **_contexto_folha(request, versao.prova)})


@xframe_options_sameorigin   # prévia da etapa 3 (iframe no próprio site)
@login_required
@so_professor
def imprimir_todas(request, uuid):
    """Todas as versões num único documento, separadas por uma página em branco (só com rodapé)."""
    prova = _prova_do_professor(request, uuid)
    versoes = list(prova.versoes.all())
    for v in versoes:
        _preparar_versao(v)
        v.url_leitor = _url_leitor(request, v)
        v.url_consulta = _url_consulta(request, v)
    contexto = _contexto_folha(request, prova)
    resumo = (f"{prova.codigo} · somente as Folhas de Resposta das {len(versoes)} versões (uma por página)"
              if contexto['so_folha'] else
              f"{prova.codigo} · {len(versoes)} versões em sequência, separadas por uma página em branco")
    return render(request, 'provas/imprimir_todas.html', {
        'prova': prova, 'versoes': versoes, **contexto, 'resumo_barra': resumo,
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
    # Respostas esperadas das questões discursivas (uma vez por questão, com a posição em cada versão)
    discursivas = {}
    for v in versoes:
        for i in v.itens.all():
            if i.questao_id:
                discursivas.setdefault(i.questao_id, {})[v.codigo] = i.posicao
    questoes = {q.pk: q for q in Questao.objects.filter(pk__in=discursivas, tipo='DISSERTATIVA')}
    esperadas = [{'questao': questoes[qid], 'posicoes': [(v.codigo, discursivas[qid].get(v.codigo)) for v in versoes]}
                 for qid in discursivas if qid in questoes]
    esperadas.sort(key=lambda e: e['posicoes'][0][1] or 999)
    return render(request, 'provas/gabarito.html', {'prova': prova, 'versoes': versoes, 'linhas': linhas,
                                                    'esperadas': esperadas, 'gerada_em': timezone.localtime()})


# ===================================================================================
# Leitor de gabarito pelo celular do professor (QR Code da Folha de Resposta + leitura óptica)
# ===================================================================================
def _url_leitor(request, versao):
    """Endereço gravado no QR Code da Folha de Resposta: abre o leitor já com o gabarito desta versão.
    Com settings.SITE_URL (ex.: https://docente.exemplo.com.br) o link independe de onde a prova foi impressa."""
    caminho = reverse('provas:leitor_versao', args=[versao.codigo])
    base = (getattr(settings, 'SITE_URL', '') or '').rstrip('/')
    return base + caminho if base else request.build_absolute_uri(caminho)


def _url_consulta(request, versao):
    """Link impresso (texto e QR Code) no rodapé das páginas de questões: o aluno consulta o gabarito da versão dele."""
    caminho = reverse('provas:consulta_gabarito', args=[versao.codigo])
    base = (getattr(settings, 'SITE_URL', '') or '').rstrip('/')
    return base + caminho if base else request.build_absolute_uri(caminho)


def _versao_por_codigo(request, codigo):
    """Versão do próprio professor pelo código impresso (P26128K2M-01); None se não for dele ou não existir."""
    codigo = (codigo or '').strip().upper()
    return (VersaoProva.objects.select_related('prova')
            .filter(codigo=codigo, prova__criador=request.user).first()) if codigo else None


def _nota_maxima(valor):
    try:
        nota = Decimal(str(valor).replace(',', '.'))
    except (InvalidOperation, ValueError):
        return Decimal('10')
    return nota if Decimal('0') < nota <= Decimal('1000') else Decimal('10')


@login_required
@so_professor
def leitor(request, codigo=None):
    """Tela mobile do leitor. Com código (link do QR Code), já carrega o gabarito daquela versão."""
    versao = _versao_por_codigo(request, codigo) if codigo else None
    if codigo and versao is None:
        messages.warning(request, f"A versão {codigo.upper()} não foi encontrada entre as suas provas. "
                                  "Confira se entrou com a conta do professor que gerou a prova.")
    provas = (Prova.objects.filter(criador=request.user, versoes__isnull=False).distinct()
              .prefetch_related('versoes')[:40])
    return render(request, 'provas/leitor.html', {
        'versao': versao, 'provas': provas, 'url_esta_tela': request.build_absolute_uri(request.path),
    })


@login_required
@so_professor
def leitor_gabarito(request, codigo):
    """Gabarito oficial da versão (ordem das questões e das alternativas desta ramificação)."""
    versao = _versao_por_codigo(request, codigo)
    if versao is None:
        return JsonResponse({'ok': False, 'erro': f"Versão {codigo.upper()} não encontrada entre as suas provas."}, status=404)
    prova = versao.prova
    questoes = correcao.gabarito_versao(versao)
    return JsonResponse({
        'ok': True, 'codigo': versao.codigo, 'numero': versao.numero,
        'prova': {'codigo': prova.codigo, 'titulo': prova.titulo, 'turma': prova.turma,
                  'url_correcoes': reverse('provas:correcoes', args=[prova.uuid])},
        'total': len(questoes), 'objetivas': len(correcao.objetivas(questoes)),
        'questoes': questoes, 'salvas': versao.correcoes.count(),
        'url_salvar': reverse('provas:leitor_salvar', args=[versao.codigo]),
    })


@login_required
@so_professor
@require_POST
def leitor_salvar(request, codigo):
    """Grava a folha conferida. A nota é recalculada aqui com o gabarito do banco."""
    versao = _versao_por_codigo(request, codigo)
    if versao is None:
        return JsonResponse({'ok': False, 'erro': 'Versão não encontrada.'}, status=404)
    try:
        dados = json.loads(request.body or b'{}')
    except (ValueError, TypeError):
        return JsonResponse({'ok': False, 'erro': 'Dados inválidos.'}, status=400)
    if not isinstance(dados, dict):
        return JsonResponse({'ok': False, 'erro': 'Dados inválidos.'}, status=400)
    folha = _gravar_folha(versao, request.user, dados, dados.get('nota_maxima', 10))
    return JsonResponse({'ok': True, 'id': folha.pk, 'nota': str(folha.nota), 'nota_maxima': str(folha.nota_maxima),
                         'acertos': folha.acertos, 'salvas': versao.correcoes.count()})


def _gravar_folha(versao, professor, dados, nota_maxima, questoes=None, origem=CorrecaoFolha.ORIGEM_CELULAR):
    """Cria a CorrecaoFolha; a nota é sempre recalculada com o gabarito do banco (celular e lote)."""
    questoes = questoes if questoes is not None else correcao.gabarito_versao(versao)
    marcacoes = correcao.normalizar_marcacoes(dados.get('marcacoes'), len(questoes))
    resultado = correcao.calcular(questoes, marcacoes, _nota_maxima(nota_maxima))
    return CorrecaoFolha.objects.create(
        versao=versao, professor=professor,
        aluno=str(dados.get('aluno') or '').strip()[:150], matricula=str(dados.get('matricula') or '').strip()[:40],
        marcacoes=marcacoes, acertos=resultado['acertos'], erros=resultado['erros'], brancos=resultado['brancos'],
        anuladas=resultado['anuladas'], nota=resultado['nota'], nota_maxima=resultado['nota_maxima'],
        ajustes_manuais=max(0, min(500, _inteiro(dados.get('ajustes'), 0))), origem=origem)


# ===================================================================================
# Correção em lote (computador): fotos ou PDF escaneado de várias Folhas de Resposta
# ===================================================================================
LIMITE_LOTE = 300


@login_required
@so_professor
def correcao_lote(request, uuid):
    """Tela da correção em lote. A leitura (QR Code + bolinhas) roda no navegador, com o mesmo motor do leitor."""
    prova = _prova_do_professor(request, uuid)
    versoes = list(prova.versoes.all())
    from academico.models import Aluno
    nomes = sorted({(a.user.get_full_name() or a.user.username).strip()
                    for a in Aluno.objects.filter(turmas__professor=request.user).select_related('user').distinct()[:800]})
    return render(request, 'provas/correcao_lote.html', {
        'prova': prova, 'versoes': versoes, 'nomes_alunos': nomes,
        'versoes_json': [{'codigo': v.codigo, 'numero': v.numero} for v in versoes],
        'n_correcoes': CorrecaoFolha.objects.filter(versao__prova=prova).count(), 'limite': LIMITE_LOTE,
    })


@login_required
@so_professor
@require_POST
def correcao_lote_salvar(request, uuid):
    """Grava as folhas conferidas no lote. Folha de versão de outra prova é recusada (não grava nada dela)."""
    prova = _prova_do_professor(request, uuid)
    try:
        dados = json.loads(request.body or b'{}')
    except (ValueError, TypeError):
        return JsonResponse({'ok': False, 'erro': 'Dados inválidos.'}, status=400)
    folhas = dados.get('folhas') if isinstance(dados, dict) else None
    if not isinstance(folhas, list) or not folhas:
        return JsonResponse({'ok': False, 'erro': 'Nenhuma folha para salvar.'}, status=400)
    if len(folhas) > LIMITE_LOTE:
        return JsonResponse({'ok': False, 'erro': f'Envie no máximo {LIMITE_LOTE} folhas por vez.'}, status=400)
    versoes = {v.codigo: v for v in prova.versoes.all()}
    gabaritos = {}
    salvas, recusadas = [], []
    with transaction.atomic():
        for i, folha in enumerate(folhas):
            if not isinstance(folha, dict):
                recusadas.append({'indice': i, 'erro': 'Folha inválida.'})
                continue
            versao = versoes.get(str(folha.get('codigo') or '').strip().upper())
            if versao is None:
                recusadas.append({'indice': i, 'erro': 'Versão não pertence a esta prova.'})
                continue
            if versao.pk not in gabaritos:
                gabaritos[versao.pk] = correcao.gabarito_versao(versao)
            f = _gravar_folha(versao, request.user, folha, dados.get('nota_maxima', 10), gabaritos[versao.pk],
                              origem=CorrecaoFolha.ORIGEM_LOTE)
            salvas.append({'indice': i, 'id': f.pk, 'nota': str(f.nota), 'acertos': f.acertos})
    return JsonResponse({'ok': True, 'salvas': salvas, 'recusadas': recusadas,
                         'total': CorrecaoFolha.objects.filter(versao__prova=prova).count(),
                         'url_relatorio': reverse('provas:relatorio', args=[prova.uuid]),
                         'url_correcoes': reverse('provas:correcoes', args=[prova.uuid])})


# ===================================================================================
# Relatório da prova: turma, alunos e análise de cada questão (todas as versões juntas)
# ===================================================================================
def _csv_decimal(valor):
    return '' if valor is None else str(valor).replace('.', ',')


@login_required
@so_professor
def relatorio_prova(request, uuid):
    prova = _prova_do_professor(request, uuid)
    from . import relatorio
    dados = relatorio.analisar(prova)
    formato = request.GET.get('formato')
    if formato == 'csv':
        import csv
        from django.http import HttpResponse
        tipo = 'questoes' if request.GET.get('tipo') == 'questoes' else 'alunos'
        resposta = HttpResponse(content_type='text/csv; charset=utf-8')
        resposta['Content-Disposition'] = f'attachment; filename="relatorio-{prova.codigo}-{tipo}.csv"'
        resposta.write('\ufeff')   # BOM: o Excel abre os acentos certos
        w = csv.writer(resposta, delimiter=';')
        if tipo == 'alunos':
            w.writerow(['Aluno', 'Matrícula', 'Versão', 'Acertos', 'Erros', 'Brancos', 'Anuladas', 'Nota', 'Nota máxima', '%', 'Corrigida em'])
            for a in dados['alunos']:
                f = a['folha']
                w.writerow([f.aluno, f.matricula, f.versao.codigo, f.acertos, f.erros, f.brancos, f.anuladas,
                            _csv_decimal(f.nota), _csv_decimal(f.nota_maxima), _csv_decimal(a['pct']),
                            timezone.localtime(f.criada_em).strftime('%d/%m/%Y %H:%M')])
        else:
            letras = correcao.LETRAS
            w.writerow(['Nº', 'Identificador', 'Posição nas versões', 'Enunciado', 'Correta', 'Folhas', 'Acertos', '% acerto',
                        'Discriminação', 'Brancos', 'Anuladas'] + [f'Marcou {l}' for l in letras] + ['Alertas'])
            for q in dados['questoes']:
                marcas = {d['letra']: d['n'] for d in q['distribuicao']}
                w.writerow([q['numero'], q['identificador'], ' '.join(f'V{v}:{p}' for v, p in q['posicoes']),
                            q['enunciado'][:300], q['correta_rotulo'], q['n'], q['acertos'], _csv_decimal(q['p']),
                            _csv_decimal(q['d']), q['brancos'], q['anuladas']]
                           + [marcas.get(l, '') for l in letras] + [' | '.join(t for _, t in q['alertas'])])
        return resposta
    return render(request, 'provas/relatorio.html', {'prova': prova, **dados,
                                                     'imprimir': request.GET.get('imprimir') == '1'})


@login_required
@so_professor
def correcoes_prova(request, uuid):
    """Folhas corrigidas pelo celular, de todas as versões da prova."""
    prova = _prova_do_professor(request, uuid)
    correcoes = list(CorrecaoFolha.objects.filter(versao__prova=prova).select_related('versao'))
    notas = [c.nota for c in correcoes]
    media = (sum(notas) / len(notas)).quantize(Decimal('0.01')) if notas else None
    return render(request, 'provas/correcoes.html', {'prova': prova, 'correcoes': correcoes, 'media': media})


@login_required
@so_professor
@require_POST
def excluir_correcao(request, uuid, correcao_id):
    prova = _prova_do_professor(request, uuid)
    folha = get_object_or_404(CorrecaoFolha, pk=correcao_id, versao__prova=prova)
    folha.delete()
    messages.success(request, "Correção excluída.")
    volta = request.POST.get('next', '')
    if volta and url_has_allowed_host_and_scheme(volta, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(volta)
    return redirect('provas:correcoes', uuid=prova.uuid)


# ===================================================================================
# Correções salvas: todas as folhas do professor (celular e lote), de todas as provas
# ===================================================================================
POR_PAGINA_CORRECOES = 50


def _filtrar_correcoes(request):
    folhas = (CorrecaoFolha.objects.filter(versao__prova__criador=request.user)
              .select_related('versao__prova').order_by('-criada_em', '-pk'))
    filtros = {'q': request.GET.get('q', '').strip()[:100], 'prova': request.GET.get('prova', '').strip(),
               'origem': request.GET.get('origem', '').strip()}
    if filtros['q']:
        folhas = folhas.filter(Q(aluno__icontains=filtros['q']) | Q(matricula__icontains=filtros['q']))
    if filtros['prova']:
        try:
            folhas = folhas.filter(versao__prova__uuid=uuid_lib.UUID(filtros['prova']))
        except ValueError:
            filtros['prova'] = ''
    if filtros['origem'] in dict(CorrecaoFolha.ORIGENS):
        folhas = folhas.filter(origem=filtros['origem'])
    else:
        filtros['origem'] = ''
    return folhas, filtros


def _marcar_duplicatas(pagina):
    """Possível folha repetida: mesma versão, mesmo aluno e mesmas respostas de outra correção salva."""
    versoes = {f.versao_id for f in pagina}
    vistas = {}
    for pk, versao_id, aluno, marcacoes in (CorrecaoFolha.objects.filter(versao_id__in=versoes)
                                            .values_list('pk', 'versao_id', 'aluno', 'marcacoes')):
        vistas.setdefault((versao_id, aluno.strip().lower(), json.dumps(marcacoes)), []).append(pk)
    for f in pagina:
        iguais = vistas.get((f.versao_id, f.aluno.strip().lower(), json.dumps(f.marcacoes)), [])
        f.repetida = len(iguais) > 1


@login_required
@so_professor
def todas_correcoes(request):
    folhas, filtros = _filtrar_correcoes(request)
    if request.GET.get('formato') == 'csv':
        import csv
        from django.http import HttpResponse
        resposta = HttpResponse(content_type='text/csv; charset=utf-8')
        resposta['Content-Disposition'] = 'attachment; filename="correcoes-salvas.csv"'
        resposta.write('\ufeff')
        w = csv.writer(resposta, delimiter=';')
        w.writerow(['Corrigida em', 'Por', 'Prova', 'Título', 'Turma', 'Versão', 'Aluno', 'Matrícula', 'Acertos', 'Erros',
                    'Brancos', 'Anuladas', 'Nota', 'Nota máxima', 'Ajustes manuais', 'Respostas'])
        for f in folhas[:5000]:
            p = f.versao.prova
            w.writerow([timezone.localtime(f.criada_em).strftime('%d/%m/%Y %H:%M'), f.get_origem_display(), p.codigo, p.titulo,
                        p.turma, f.versao.codigo, f.aluno, f.matricula, f.acertos, f.erros, f.brancos, f.anuladas,
                        str(f.nota).replace('.', ','), str(f.nota_maxima).replace('.', ','), f.ajustes_manuais,
                        ' '.join(m or '-' for m in f.marcacoes)])
        return resposta
    from django.core.paginator import Paginator
    pagina = Paginator(folhas, POR_PAGINA_CORRECOES).get_page(request.GET.get('pagina'))
    _marcar_duplicatas(pagina.object_list)
    resumo = folhas.aggregate(total=Count('pk'), celular=Count('pk', filter=Q(origem=CorrecaoFolha.ORIGEM_CELULAR)),
                              lote=Count('pk', filter=Q(origem=CorrecaoFolha.ORIGEM_LOTE)),
                              provas=Count('versao__prova', distinct=True))
    provas = (Prova.objects.filter(criador=request.user, versoes__correcoes__isnull=False).distinct()
              .order_by('-criada_em').only('uuid', 'codigo', 'titulo'))
    sem_pagina = request.GET.copy()
    sem_pagina.pop('pagina', None)
    sem_pagina.pop('formato', None)
    return render(request, 'provas/todas_correcoes.html', {
        'pagina': pagina, 'filtros': filtros, 'resumo': resumo, 'provas': provas, 'origens': CorrecaoFolha.ORIGENS,
        'filtrando': any(filtros.values()), 'query': sem_pagina.urlencode(), 'aqui': request.get_full_path(),
    })


# ===================================================================================
# Exclusão de prova (com a senha do professor) e backup (arquivo .json) para importar depois
# ===================================================================================
MAX_SENHAS_ERRADAS = 5
BLOQUEIO_SENHA_MIN = 15


def _bloqueio_senha(request):
    """Minutos restantes de bloqueio depois de muitas senhas erradas (0 = liberado)."""
    agora = timezone.now().timestamp()
    falhas = [t for t in request.session.get('provas_senha_falhas', []) if agora - t < BLOQUEIO_SENHA_MIN * 60]
    request.session['provas_senha_falhas'] = falhas
    if len(falhas) >= MAX_SENHAS_ERRADAS:
        return max(1, round((BLOQUEIO_SENHA_MIN * 60 - (agora - falhas[0])) / 60))
    return 0


@login_required
@so_professor
def excluir_prova(request, uuid):
    from . import backup
    from .models import ProvaBackup
    prova = _prova_do_professor(request, uuid)
    contagem = {'versoes': prova.versoes.count(), 'folhas': CorrecaoFolha.objects.filter(versao__prova=prova).count()}
    erro = ''
    bloqueio = _bloqueio_senha(request)
    if request.method == 'POST' and not bloqueio:
        if not request.user.has_usable_password():
            erro = 'Sua conta não tem senha cadastrada: defina uma senha no seu perfil para poder excluir provas.'
        elif not request.user.check_password(request.POST.get('senha', '')):
            request.session['provas_senha_falhas'] = request.session.get('provas_senha_falhas', []) + [timezone.now().timestamp()]
            bloqueio = _bloqueio_senha(request)
            restantes = MAX_SENHAS_ERRADAS - len(request.session['provas_senha_falhas'])
            erro = 'Senha incorreta.' + (f' Mais {restantes} tentativa{"s" if restantes > 1 else ""} antes do bloqueio.' if restantes > 0 else '')
        else:
            request.session.pop('provas_senha_falhas', None)
            with transaction.atomic():
                copia = ProvaBackup.objects.create(professor=request.user, codigo=prova.codigo, titulo=prova.titulo,
                                                   dados=backup.gerar(prova))
                prova.delete()
            request.session['provas_baixar_backup'] = copia.pk
            messages.success(request, f'Prova {copia.codigo} excluída. O arquivo de backup foi baixado e também fica guardado '
                                      'em "Importar backup", onde dá para restaurar a prova.')
            return redirect('provas:listar')
    return render(request, 'provas/excluir.html', {'prova': prova, 'erro': erro, 'bloqueio': bloqueio, **contagem},
                  status=400 if erro else 200)


@login_required
@so_professor
def backups_provas(request):
    """Importar uma prova pelo arquivo de backup, ou restaurar um backup guardado de prova excluída."""
    from . import backup
    from .models import ProvaBackup
    if request.method == 'POST':
        arquivo = request.FILES.get('arquivo')
        if not arquivo:
            messages.error(request, 'Escolha o arquivo de backup (.json).')
            return redirect('provas:backups')
        try:
            prova, avisos = backup.restaurar(backup.ler_arquivo(arquivo), request.user)
        except backup.ErroBackup as e:
            messages.error(request, str(e))
            return redirect('provas:backups')
        return _depois_de_restaurar(request, prova, avisos)
    copias = list(ProvaBackup.objects.filter(professor=request.user).defer('dados')[:200])
    resumos = dict(ProvaBackup.objects.filter(pk__in=[c.pk for c in copias]).values_list('pk', 'dados'))
    for c in copias:
        c.resumo = backup.resumo(resumos.get(c.pk) or {})
    return render(request, 'provas/backups.html', {'copias': copias, 'limite_mb': backup.LIMITE_BYTES // (1024 * 1024)})


def _depois_de_restaurar(request, prova, avisos):
    messages.success(request, f'Prova {prova.codigo} ({prova.titulo}) importada.')
    for aviso in avisos:
        messages.warning(request, aviso)
    return redirect('provas:listar')


@login_required
@so_professor
@require_POST
def restaurar_backup(request, backup_id):
    from . import backup
    from .models import ProvaBackup
    copia = get_object_or_404(ProvaBackup, pk=backup_id, professor=request.user)
    try:
        prova, avisos = backup.restaurar(copia.dados, request.user)
    except backup.ErroBackup as e:
        messages.error(request, str(e))
        return redirect('provas:backups')
    copia.restaurado_em = timezone.now()
    copia.save(update_fields=['restaurado_em'])
    return _depois_de_restaurar(request, prova, avisos)


@login_required
@so_professor
def baixar_backup(request, backup_id):
    from django.http import HttpResponse
    from . import backup
    from .models import ProvaBackup
    copia = get_object_or_404(ProvaBackup, pk=backup_id, professor=request.user)
    resposta = HttpResponse(backup.para_arquivo(copia.dados), content_type='application/json; charset=utf-8')
    resposta['Content-Disposition'] = f'attachment; filename="{backup.nome_arquivo(copia.codigo, copia.criado_em)}"'
    return resposta


# ===================================================================================
# Consulta do gabarito pelo aluno (link/QR Code no rodapé da prova), liberada pelo professor
# ===================================================================================
def _ler_data_hora(texto):
    """Valor de <input type="datetime-local"> (2026-12-20T14:30) no fuso do sistema; None se inválido."""
    try:
        valor = datetime.datetime.fromisoformat((texto or '').strip())
    except ValueError:
        return None
    return timezone.make_aware(valor) if timezone.is_naive(valor) else valor


@login_required
@so_professor
def liberar_gabarito(request, uuid):
    """Define quando o aluno pode consultar o gabarito: numa data/hora marcada ou agora; ou fecha a consulta."""
    prova = _prova_do_professor(request, uuid)
    erro = ''
    if request.method == 'POST':
        acao = request.POST.get('acao')
        if acao == 'agora':
            prova.gabarito_liberado_em = timezone.now()
            msg = 'Gabarito liberado: os alunos já podem consultar pelo link ou QR Code da prova.'
        elif acao == 'fechar':
            prova.gabarito_liberado_em = None
            msg = 'Consulta do gabarito fechada. Os alunos veem o aviso de que ele ainda não foi liberado.'
        else:
            quando = _ler_data_hora(request.POST.get('abertura'))
            if quando is None:
                erro = 'Informe a data e a hora de abertura.'
            else:
                prova.gabarito_liberado_em = quando
                local = timezone.localtime(quando)
                msg = (f'Gabarito liberado desde {local:%d/%m/%Y às %H:%M}.' if quando <= timezone.now() else
                       f'Gabarito será liberado em {local:%d/%m/%Y às %H:%M}.')
        if not erro:
            prova.save(update_fields=['gabarito_liberado_em', 'atualizada_em'])
            messages.success(request, msg)
            return redirect('provas:liberar_gabarito', uuid=prova.uuid)
    versoes = list(prova.versoes.all())
    for v in versoes:
        v.url_consulta = _url_consulta(request, v)
    abertura = timezone.localtime(prova.gabarito_liberado_em) if prova.gabarito_liberado_em else None
    return render(request, 'provas/liberar_gabarito.html', {
        'prova': prova, 'versoes': versoes, 'erro': erro, 'abertura': abertura,
        'agendado': abertura is not None and not prova.gabarito_liberado,
        'valor_campo': (abertura or (timezone.localtime() + datetime.timedelta(days=1)).replace(
            hour=8, minute=0)).strftime('%Y-%m-%dT%H:%M'),
    }, status=400 if erro else 200)


def consulta_gabarito(request, codigo):
    """Página pública aberta pelo QR Code do rodapé da prova: o gabarito da versão, depois de liberado.
    Antes disso, só o aviso (com a data marcada, se houver). O professor dono vê uma prévia a qualquer momento."""
    versao = get_object_or_404(VersaoProva.objects.select_related('prova'), codigo=(codigo or '').strip().upper())
    prova = versao.prova
    previa = request.user.is_authenticated and prova.criador_id == request.user.pk
    liberado = prova.gabarito_liberado
    if liberado or previa:
        _preparar_versao(versao)
    abertura = timezone.localtime(prova.gabarito_liberado_em) if prova.gabarito_liberado_em else None
    resposta = render(request, 'provas/consulta_gabarito.html', {
        'prova': prova, 'versao': versao, 'liberado': liberado, 'previa': previa and not liberado,
        'mostrar': liberado or previa, 'abertura': abertura,
        'itens': getattr(versao, 'itens_montados', []),
    })
    resposta['X-Robots-Tag'] = 'noindex'
    return resposta
