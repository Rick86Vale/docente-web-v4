# provas/geracao.py
"""Geração das versões de uma prova (determinística: a semente da prova reproduz o resultado).

Regras
- Base comum: N - k questões, iguais em todas as versões.
- Exclusivas: k questões por versão, que não aparecem em nenhuma outra versão.
  Modo "ordem" -> k = 0; modo "questões" + "exata" -> k = N; modo "questões" + "base" -> k informado.
- Ordem "canônica" (sem embaralhar): disciplina, capítulo e identificador. As exclusivas de cada
  versão ocupam as mesmas posições ("substituem" as da V1), o que facilita comparar as versões.
- Embaralhar questões/alternativas usa uma semente por versão, registrada no banco.
  Certo/Errado mantém a ordem Certo, Errado; dissertativa não tem alternativas.
"""
import random
import string

from django.db import transaction

from .models import ItemVersao, Prova, VersaoProva, necessarias


def letra(indice):
    return string.ascii_uppercase[indice] if indice < 26 else str(indice + 1)


def validar_configuracao(total, diferentes, versoes, modo_variacao, modo_quantidade,
                         embaralhar_questoes, embaralhar_alternativas, disponiveis):
    """Lista de erros (vazia = pode gerar)."""
    erros = []
    if total < 1:
        erros.append("Informe ao menos 1 questão por versão.")
    if versoes < 1 or versoes > 26:
        erros.append("O número de versões deve ficar entre 1 e 26.")
    k = 0
    if modo_variacao == Prova.MODO_QUESTOES and versoes > 1:
        if modo_quantidade == Prova.QTD_EXATA:
            k = total
        else:
            k = diferentes
            if k < 1 or k > total:
                erros.append(f"As questões diferentes por versão devem ficar entre 1 e {total}.")
    if modo_variacao == Prova.MODO_ORDEM and versoes > 1 and not (embaralhar_questoes or embaralhar_alternativas):
        erros.append("No modo 'mesmas questões', marque embaralhar as questões e/ou as alternativas; "
                     "sem isso todas as versões sairiam iguais.")
    if not erros:
        precisa = necessarias(total, k, versoes)
        if disponiveis < precisa:
            erros.append(f"Esta configuração precisa de {precisa} questões diferentes no banco selecionado, "
                         f"mas só há {disponiveis}. Selecione mais questões ou reduza o total, as diferentes "
                         f"ou o número de versões.")
    return erros


def _chave_canonica(q):
    return (q.disciplina.nome if q.disciplina_id else '', q.aula.ordem if q.aula_id else 10 ** 6, q.identificador)


def _ordem_alternativas(questao, rng, embaralhar):
    alternativas = list(questao.alternativas.all().order_by('pk'))
    if embaralhar and questao.tipo == 'MULTIPLA_ESCOLHA':
        rng.shuffle(alternativas)
    return alternativas


def _letra_correta(questao, alternativas):
    for i, alt in enumerate(alternativas):
        if alt.correta:
            return (alt.texto or '').strip().capitalize() if questao.tipo == 'CERTO_ERRADO' else letra(i)
    return ''


def _criar_item(versao, posicao, questao, comum, rng, embaralhar_alt):
    alternativas = _ordem_alternativas(questao, rng, embaralhar_alt)
    return ItemVersao(versao=versao, posicao=posicao, questao=questao, identificador_questao=questao.identificador,
                      comum=comum, ordem_alternativas=[a.pk for a in alternativas],
                      letra_correta=_letra_correta(questao, alternativas))


@transaction.atomic
def gerar_versoes(prova):
    """Apaga as versões atuais e gera de novo a partir da semente da prova.

    Com ordem definida pelo professor (etapa 2, prova.ordem_banco): as questões entram nessa ordem —
    primeiro a base comum, depois as exclusivas da V1, da V2..., e as que sobram ficam de reserva para trocas.
    Sem ordem (provas antigas): sorteio pela semente e ordem pedagógica (disciplina, capítulo, código)."""
    rng = random.Random(prova.semente)
    banco = list(prova.questoes.select_related('disciplina', 'aula').order_by('pk'))
    ordem = {qid: i for i, qid in enumerate(prova.ordem_banco or [])}
    if ordem:
        banco.sort(key=lambda q: (ordem.get(q.pk, len(ordem)), q.pk))
        chave = lambda q: ordem.get(q.pk, len(ordem))   # noqa: E731 - mantém a ordem do professor
    else:
        rng.shuffle(banco)
        chave = _chave_canonica

    k = prova.diferentes_efetivo
    base = banco[:prova.base_comum]
    resto = banco[prova.base_comum:]
    versoes_questoes = [resto[i * k:(i + 1) * k] for i in range(prova.num_versoes)] if k else \
        [[] for _ in range(prova.num_versoes)]

    # Posições canônicas: a V1 em ordem pedagógica; as exclusivas das demais ocupam as mesmas vagas
    v1 = sorted(base + versoes_questoes[0], key=chave)
    vagas_exclusivas = [i for i, q in enumerate(v1) if q not in base]

    prova.versoes.all().delete()
    for n in range(1, prova.num_versoes + 1):
        versao = VersaoProva.objects.create(prova=prova, numero=n, semente=prova.semente * 100 + n)
        rng_v = random.Random(versao.semente)
        exclusivas = sorted(versoes_questoes[n - 1], key=chave)
        lista = list(v1)
        for vaga, q in zip(vagas_exclusivas, exclusivas):
            lista[vaga] = q
        if prova.embaralhar_questoes:
            rng_v.shuffle(lista)
        base_ids = {q.pk for q in base}
        ItemVersao.objects.bulk_create([
            _criar_item(versao, pos, q, q.pk in base_ids, rng_v, prova.embaralhar_alternativas)
            for pos, q in enumerate(lista, start=1)
        ])
    return prova


def questoes_em_uso(prova):
    return set(ItemVersao.objects.filter(versao__prova=prova, questao__isnull=False).values_list('questao_id', flat=True))


@transaction.atomic
def trocar_questao(item):
    """Troca a questão do item por outra do banco ainda não usada em nenhuma versão (de preferência do mesmo
    tipo e disciplina). Item da base comum: troca em todas as versões. Devolve a nova questão ou None."""
    prova = item.versao.prova
    usadas = questoes_em_uso(prova)
    candidatas = list(prova.questoes.exclude(pk__in=usadas).select_related('disciplina', 'aula'))
    if not candidatas:
        return None
    atual = item.questao
    if atual is not None:
        candidatas.sort(key=lambda q: (q.tipo != atual.tipo, q.disciplina_id != atual.disciplina_id))
        melhor = (candidatas[0].tipo == atual.tipo, candidatas[0].disciplina_id == atual.disciplina_id)
        candidatas = [q for q in candidatas if (q.tipo == atual.tipo, q.disciplina_id == atual.disciplina_id) == melhor]
    nova = random.Random().choice(candidatas)

    if item.comum and atual is not None:
        alvos = list(ItemVersao.objects.filter(versao__prova=prova, questao=atual).select_related('versao'))
    else:
        alvos = [item]
    for alvo in alvos:
        rng = random.Random(f"{alvo.versao.semente}-{nova.pk}")
        novo = _criar_item(alvo.versao, alvo.posicao, nova, alvo.comum, rng, prova.embaralhar_alternativas)
        alvo.questao, alvo.identificador_questao = nova, nova.identificador
        alvo.ordem_alternativas, alvo.letra_correta = novo.ordem_alternativas, novo.letra_correta
        alvo.save(update_fields=['questao', 'identificador_questao', 'ordem_alternativas', 'letra_correta'])
    return nova


@transaction.atomic
def mover_item(item, direcao):
    """Sobe (-1) ou desce (+1) a questão dentro da própria versão."""
    vizinho = ItemVersao.objects.filter(versao=item.versao, posicao=item.posicao + direcao).first()
    if not vizinho:
        return False
    a, b = item.posicao, vizinho.posicao
    item.posicao = 0
    item.save(update_fields=['posicao'])
    vizinho.posicao = a
    vizinho.save(update_fields=['posicao'])
    item.posicao = b
    item.save(update_fields=['posicao'])
    return True


@transaction.atomic
def reordenar_versao(versao, ids):
    """Nova ordem das questões de uma versão (lista com os ids de TODOS os itens, na ordem desejada)."""
    itens = {i.pk: i for i in versao.itens.all()}
    if sorted(ids) != sorted(itens) or len(ids) != len(set(ids)):
        return False
    # Duas passadas para não esbarrar no unique (versao, posicao)
    deslocamento = len(ids) + 1000
    for item in itens.values():
        item.posicao += deslocamento
    ItemVersao.objects.bulk_update(itens.values(), ['posicao'])
    for pos, pk in enumerate(ids, start=1):
        itens[pk].posicao = pos
    ItemVersao.objects.bulk_update(itens.values(), ['posicao'])
    return True


def montar_versao(versao):
    """Itens da versão prontos para exibir/imprimir: questão, alternativas na ordem da versão e letras."""
    itens = list(versao.itens.select_related('questao__disciplina', 'questao__aula').prefetch_related('questao__alternativas'))
    prova = versao.prova
    for item in itens:
        q = item.questao
        item.n_linhas = prova.linhas_da_questao(q)
        item.linhas = range(item.n_linhas)
        item.alternativas_ordenadas, item.alternativas_com_imagem = [], False
        if q is not None:
            por_id = {a.pk: a for a in q.alternativas.all()}
            ordem = [por_id[i] for i in item.ordem_alternativas if i in por_id]
            ordem += [a for a in por_id.values() if a.pk not in item.ordem_alternativas]  # alternativa criada depois
            for i, alt in enumerate(ordem):
                alt.letra = letra(i)
            item.alternativas_ordenadas = ordem
            # Alternativas com imagem: a folha de impressão as organiza em grade (2 por linha)
            item.alternativas_com_imagem = any(a.imagem for a in ordem)
    return itens
