# acesso/services.py
"""Regras de liberação dos professores. Toda mudança passa por aqui (admin hoje; pagamento amanhã)."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import AVISO_DIAS, AVISO_LOGIN_DIAS, HistoricoLiberacao, LiberacaoProfessor as L, fim_do_prazo


def obter(professor):
    """Liberação do professor; cria como 'não liberado' se ainda não existir."""
    lib = getattr(professor, '_liberacao_cache', None)
    if lib is None:
        lib, _ = L.objects.get_or_create(professor=professor, defaults={'impedido_desde': timezone.now()})
        professor._liberacao_cache = lib
    return lib


def _registrar(lib, acao, por=None, valor=None, referencia='', observacao=''):
    HistoricoLiberacao.objects.create(
        liberacao=lib, acao=acao, modalidade=lib.modalidade, origem=lib.origem,
        inicio_em=lib.inicio_em, expira_em=lib.expira_em, valor=valor,
        referencia_pagamento=referencia, observacao=observacao, feito_por=por)


@transaction.atomic
def liberar(professor, modalidade, por=None, origem='manual', valor=None, referencia='', observacao=''):
    """Libera (ou troca a modalidade) começando um período novo agora.
    No modo teste o prazo só começa no primeiro uso real (registrar_uso)."""
    if modalidade not in L.DURACAO:
        raise ValueError('Modalidade inválida para liberação.')
    lib = obter(professor)
    agora = timezone.now()
    acao = 'liberar' if not lib.liberado(agora) else ('alterar' if lib.modalidade != modalidade else 'liberar')
    lib.modalidade, lib.origem, lib.liberado_em = modalidade, origem, agora
    lib.impedido_desde = None
    if modalidade == L.TESTE:
        lib.primeiro_acesso_em = lib.inicio_em = lib.expira_em = None
    else:
        lib.inicio_em = agora
        lib.expira_em = fim_do_prazo(agora, L.DURACAO[modalidade])
    lib.atualizado_por = por
    lib.observacao = observacao
    lib.save()
    _registrar(lib, acao, por, valor, referencia, observacao)
    return lib


@transaction.atomic
def renovar(professor, por=None, origem='manual', valor=None, referencia='', observacao=''):
    """Mais um ciclo da modalidade atual (mensal/trimestral). Ainda dentro do prazo: soma a partir do
    vencimento (sem perder dias). Já vencido: conta a partir de agora."""
    lib = obter(professor)
    if lib.modalidade not in (L.MENSAL, L.TRIMESTRAL):
        raise ValueError('Só é possível renovar as modalidades mensal e trimestral.')
    agora = timezone.now()
    base = lib.expira_em if lib.expira_em and lib.expira_em > agora else agora
    if base == agora:
        lib.inicio_em = agora
    lib.expira_em = fim_do_prazo(base, L.DURACAO[lib.modalidade])
    lib.liberado_em, lib.origem, lib.impedido_desde, lib.atualizado_por = agora, origem, None, por
    lib.save()
    _registrar(lib, 'renovar', por, valor, referencia, observacao)
    return lib


@transaction.atomic
def bloquear(professor, por=None, observacao=''):
    lib = obter(professor)
    agora = timezone.now()
    # Se já estava sem acesso (vencido), a contagem do impedimento continua de onde estava
    lib.impedido_desde = lib.inicio_impedimento(agora) or agora
    lib.modalidade, lib.atualizado_por, lib.observacao = L.BLOQUEADO, por, observacao
    lib.save()
    _registrar(lib, 'bloquear', por, observacao=observacao)
    return lib


def registrar_uso(professor):
    """Chamado a cada requisição do professor: inicia o teste no primeiro uso real e guarda
    o início do impedimento quando o prazo vence. Devolve a liberação."""
    lib = obter(professor)
    agora = timezone.now()
    if lib.aguardando_primeiro_uso():
        lib.primeiro_acesso_em = lib.inicio_em = agora
        lib.expira_em = fim_do_prazo(agora, L.DURACAO[L.TESTE])
        lib.save(update_fields=['primeiro_acesso_em', 'inicio_em', 'expira_em', 'atualizado_em'])
        _registrar(lib, 'primeiro_uso')
    elif lib.expirado(agora) and lib.impedido_desde is None:
        lib.impedido_desde = lib.expira_em
        lib.save(update_fields=['impedido_desde', 'atualizado_em'])
    return lib


def professor_liberado(professor):
    return obter(professor).liberado()


def alunos_bloqueados(professor_id):
    """Os alunos do professor perderam o acesso às aulas (professor impedido há mais de 90 dias)?"""
    lib = L.objects.filter(professor_id=professor_id).first()
    return bool(lib and lib.alunos_bloqueados())


def painel():
    """Todos os professores com a liberação e os alertas (para as telas do administrador)."""
    User = get_user_model()
    agora = timezone.now()
    existentes = {l.professor_id: l for l in L.objects.all()}
    linhas = []
    for prof in User.objects.filter(tipo_usuario='PROFESSOR').order_by('first_name', 'last_name', 'username'):
        lib = existentes.get(prof.pk) or obter(prof)
        linhas.append({
            'professor': prof, 'lib': lib, 'situacao': lib.situacao(agora), 'alerta': lib.alerta(agora),
            'dias_restantes': lib.dias_restantes(agora), 'dias_impedido': lib.dias_impedido(agora),
            'alunos_bloqueados': lib.alunos_bloqueados(agora), 'alunos_bloqueados_em': lib.alunos_bloqueados_em(agora),
        })
    return linhas


def alertas_vencimento():
    """Liberações mensais/trimestrais com 5 dias ou menos até o último dia (o mais urgente primeiro)."""
    agora = timezone.now()
    limite = fim_do_prazo(agora, AVISO_DIAS)
    libs = (L.objects.filter(modalidade__in=[L.MENSAL, L.TRIMESTRAL], expira_em__gt=agora, expira_em__lte=limite)
            .select_related('professor').order_by('expira_em'))
    return [{'lib': l, 'professor': l.professor, 'alerta': l.alerta(agora), 'dias_restantes': l.dias_restantes(agora)}
            for l in libs]


def professores_com_alunos_bloqueados():
    """IDs dos professores impedidos há mais de 90 dias (o conteúdo deles fica suspenso para os alunos)."""
    agora = timezone.now()
    candidatos = L.objects.exclude(modalidade=L.TESTE, expira_em__isnull=True)
    return {l.professor_id for l in candidatos if l.alunos_bloqueados(agora)}


def aviso_login(user, agora=None):
    """Aviso mostrado a cada login quando restam AVISO_LOGIN_DIAS dias ou menos de acesso.

    Professor: dias até o fim da própria liberação. Aluno: o acesso às aulas de um professor sem liberação
    acaba 90 dias depois do impedimento; avisa quando faltam AVISO_LOGIN_DIAS dias ou menos para isso.
    Devolve um dict serializável (vai para a sessão) ou None."""
    from usuarios.papeis import eh_administrador
    if not user.is_authenticated or eh_administrador(user):
        return None
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    if user.tipo_usuario == 'PROFESSOR':
        lib = obter(user)
        dias = lib.dias_restantes(agora)
        if dias is None or dias > AVISO_LOGIN_DIAS:
            return None
        return {'perfil': 'professor', 'dias': dias, 'ate': timezone.localdate(lib.expira_em).isoformat()}
    if user.tipo_usuario != 'ALUNO':
        return None
    from academico.models import Turma
    turmas = (Turma.objects.filter(alunos_na_turma__user=user).select_related('professor')
              .order_by('professor_id', 'nome'))
    por_professor = {}
    for t in turmas:
        por_professor.setdefault(t.professor, []).append(t.nome)
    libs = {l.professor_id: l for l in L.objects.filter(professor__in=list(por_professor))}
    itens = []
    for prof, nomes in por_professor.items():
        lib = libs.get(prof.pk)
        if lib is None or lib.liberado(agora) or lib.alunos_bloqueados(agora):
            continue
        fim = lib.alunos_bloqueados_em(agora)
        dias = (timezone.localdate(fim) - hoje).days
        if 0 <= dias <= AVISO_LOGIN_DIAS:
            itens.append({'professor': prof.get_full_name() or prof.username, 'turmas': sorted(set(nomes)),
                          'dias': dias, 'ate': timezone.localdate(fim).isoformat()})
    if not itens:
        return None
    itens.sort(key=lambda i: i['dias'])
    return {'perfil': 'aluno', 'dias': itens[0]['dias'], 'ate': itens[0]['ate'], 'itens': itens}
