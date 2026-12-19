# Path: planos/servicos.py
"""Regras do calendário e do reaproveitamento dos planos de aula (sem telas).

- dias_de_aula: datas de aula de uma turma/disciplina num intervalo, pelos horários cadastrados,
  pulando os dias sem aula (feriados, eventos).
- empurrar: depois de um feriado/imprevisto, cada aula ainda não dada passa para a próxima aula da turma.
- duplicar: copia um plano (BNCC, etapas e recursos) para outra turma/data, ano ou semestre.
- criar_periodo: aula avulsa, semana ou bimestre de uma vez, com o rascunho do assistente em cada aula.
"""
import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import assistente
from .models import DiaSemAula, EtapaPlano, HorarioAula, Periodo, PlanoAula, RecursoPlano

LIMITE_AULAS_PERIODO = 120
HORIZONTE_DIAS = 400


def hoje():
    return timezone.localdate()


def inicio_semana(dia):
    return dia - datetime.timedelta(days=dia.weekday())


def fim_do_tipo(tipo, inicio):
    """Fim sugerido do período: aula avulsa = o próprio dia; semana = domingo; bimestre = ~2 meses."""
    if tipo == 'AULA':
        return inicio
    if tipo == 'SEMANA':
        return inicio_semana(inicio) + datetime.timedelta(days=6)
    return inicio + datetime.timedelta(days=60)


def horarios(professor, turma, disciplina=None):
    qs = HorarioAula.objects.filter(professor=professor, turma=turma)
    if disciplina is not None:
        qs = qs.filter(disciplina=disciplina)
    return list(qs.order_by('dia_semana', 'hora_inicio'))


def datas_sem_aula(professor, turma, inicio, fim):
    qs = DiaSemAula.objects.filter(professor=professor, data__range=(inicio, fim))
    if turma is not None:
        qs = qs.filter(Q(turma__isnull=True) | Q(turma=turma))
    else:
        qs = qs.filter(turma__isnull=True)
    return set(qs.values_list('data', flat=True))


def dias_de_aula(professor, turma, disciplina, inicio, fim, dias_semana=None):
    """[(data, HorarioAula ou None)] em ordem. dias_semana (0=seg) substitui os horários cadastrados."""
    if fim < inicio:
        return []
    if dias_semana:
        grade = {int(d): [None] for d in dias_semana}
    else:
        grade = {}
        for h in horarios(professor, turma, disciplina):
            grade.setdefault(h.dia_semana, []).append(h)
    if not grade:
        return []
    folgas = datas_sem_aula(professor, turma, inicio, fim)
    saida, dia = [], inicio
    while dia <= fim and len(saida) < LIMITE_AULAS_PERIODO:
        if dia not in folgas:
            for h in grade.get(dia.weekday(), []):
                saida.append((dia, h))
        dia += datetime.timedelta(days=1)
    return saida[:LIMITE_AULAS_PERIODO]


def proximas_datas(professor, turma, disciplina, depois_de, quantidade):
    """As próximas `quantidade` datas de aula depois de `depois_de` (uma por dia). Sem horários: mesma semana +7."""
    tem_grade = bool(turma and horarios(professor, turma, disciplina))
    if not tem_grade:
        return [depois_de + datetime.timedelta(days=7 * (i + 1)) for i in range(quantidade)]
    datas, inicio = [], depois_de + datetime.timedelta(days=1)
    fim = depois_de + datetime.timedelta(days=HORIZONTE_DIAS)
    for dia, _ in dias_de_aula(professor, turma, disciplina, inicio, fim):
        if not datas or datas[-1] != dia:
            datas.append(dia)
        if len(datas) >= quantidade:
            break
    return datas


@transaction.atomic
def empurrar(professor, data, turma=None):
    """As aulas não concluídas a partir de `data` (na turma, ou em todas) passam, em ordem, para as próximas aulas.

    Cada disciplina/turma anda no seu próprio calendário de horários. Devolve quantos planos mudaram de data."""
    planos = PlanoAula.objects.filter(professor=professor, data__gte=data).exclude(situacao='CONCLUIDO')
    if turma is not None:
        planos = planos.filter(turma=turma)
    grupos = {}
    for p in planos.order_by('data', 'horario', 'pk'):
        grupos.setdefault((p.turma_id, p.disciplina_id), []).append(p)
    movidos = 0
    for lista in grupos.values():
        primeiro = lista[0]
        if primeiro.turma_id and horarios(professor, primeiro.turma, primeiro.disciplina):
            # as aulas seguem, na ordem, para as próximas datas de aula da turma (sem a data perdida)
            novas = proximas_datas(professor, primeiro.turma, primeiro.disciplina,
                                   data - datetime.timedelta(days=1), len(lista) + 1)
            novas = [d for d in novas if d != data][:len(lista)]
        else:
            # sem horários cadastrados: cada aula vai uma semana para frente
            novas = [p.data + datetime.timedelta(days=7) for p in lista]
        for plano, nova in zip(lista, novas):
            if plano.data != nova:
                plano.data = nova
                plano.save(update_fields=['data', 'atualizado_em'])
                movidos += 1
    return movidos


@transaction.atomic
def duplicar(plano, professor, turma=None, data=None, manter_turma=True):
    """Cópia completa (BNCC, etapas, recursos) como um novo plano planejado, sem observações nem link."""
    habilidades = list(plano.habilidades.all())
    etapas = list(plano.etapas.all())
    recursos = list(plano.recursos.all())
    novo = PlanoAula.objects.get(pk=plano.pk)
    novo.pk = None
    novo.id = None
    novo._state.adding = True
    import uuid as uuid_lib
    novo.uuid = uuid_lib.uuid4()
    novo.professor = professor
    novo.turma = turma if (turma is not None or not manter_turma) else plano.turma
    novo.data = data
    novo.periodo = None
    novo.origem = plano
    novo.situacao = 'PLANEJADO'
    novo.concluido_em = None
    novo.obs_funcionou = novo.obs_duvidas = novo.obs_ajustes = ''
    novo.token_link = None
    novo.compartilhado_em = None
    novo.save()
    novo.habilidades.set(habilidades)
    EtapaPlano.objects.bulk_create([
        EtapaPlano(plano=novo, ordem=e.ordem, tipo=e.tipo, titulo=e.titulo, minutos=e.minutos, descricao=e.descricao)
        for e in etapas])
    RecursoPlano.objects.bulk_create([
        RecursoPlano(plano=novo, ordem=r.ordem, tipo=r.tipo, titulo=r.titulo, url=r.url, observacao=r.observacao)
        for r in recursos])
    return novo


def copiar_etapa(etapa, destino):
    ordem = (destino.etapas.order_by('-ordem').values_list('ordem', flat=True).first() or 0) + 1
    return EtapaPlano.objects.create(plano=destino, ordem=ordem, tipo=etapa.tipo, titulo=etapa.titulo,
                                     minutos=etapa.minutos, descricao=etapa.descricao)


def copiar_recurso(recurso, destino):
    ordem = (destino.recursos.order_by('-ordem').values_list('ordem', flat=True).first() or 0) + 1
    return RecursoPlano.objects.create(plano=destino, ordem=ordem, tipo=recurso.tipo, titulo=recurso.titulo,
                                       url=recurso.url, observacao=recurso.observacao)


@transaction.atomic
def criar_periodo(professor, disciplina, turma, tipo, inicio, fim, tema, temas=None, dias_semana=None,
                  habilidades=(), metodologia='', ano_serie='', duracao_min=None):
    """Cria o Periodo e um plano por aula (data de aula), cada um com o rascunho do assistente local.

    Devolve (periodo, planos). Sem dias de aula no intervalo, devolve (None, [])."""
    temas = [t.strip() for t in (temas or []) if t.strip()]
    if tipo == 'AULA':
        hs = horarios(professor, turma, disciplina) if turma else []
        h = next((x for x in hs if x.dia_semana == inicio.weekday()), None)
        aulas = [(inicio, h)]
        fim = inicio
    else:
        aulas = dias_de_aula(professor, turma, disciplina, inicio, fim, dias_semana)
    if not aulas:
        return None, []
    periodo = Periodo.objects.create(professor=professor, disciplina=disciplina, turma=turma, tipo=tipo,
                                     inicio=inicio, fim=fim, titulo=tema[:200])
    planos = []
    for i, (dia, h) in enumerate(aulas):
        titulo = temas[i] if i < len(temas) else (tema if len(aulas) == 1 else f'{tema} — aula {i + 1}')
        duracao = duracao_min or (h.duracao_min if h else 50)
        quantidade = h.aulas if h else 1
        plano = PlanoAula.objects.create(
            professor=professor, disciplina=disciplina, turma=turma, periodo=periodo, titulo=titulo[:200],
            ano_serie=ano_serie, data=dia, horario=h.hora_inicio if h else None, duracao_min=duracao,
            quantidade_aulas=quantidade, metodologia=metodologia)
        if habilidades:
            plano.habilidades.set(habilidades)
        rascunho = assistente.gerar_local(titulo, duracao * quantidade, metodologia, list(habilidades), ano_serie)
        assistente.aplicar(plano, rascunho)
        planos.append(plano)
    return periodo, planos
