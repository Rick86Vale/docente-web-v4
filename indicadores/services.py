# indicadores/services.py
from django.db.models import Count, Q
from django.core.cache import cache
from academico.models import Turma, Disciplina, Aluno
from django.contrib.auth import get_user_model

User = get_user_model()

def get_indicadores_professor(professor_user):
    # 1. Turmas vinculadas às disciplinas deste professor ou à instituição dele
    turmas_professor = Turma.objects.filter(
        Q(disciplinas__professor=professor_user) | Q(professor=professor_user)
    ).distinct()

    # 2. Alunos únicos vinculados a essas turmas
    alunos_professor = Aluno.objects.filter(turmas__in=turmas_professor).distinct()

    # 3. Quantos desses alunos estão online agora (verificando o cache)
    alunos_online_count = sum(1 for aluno in alunos_professor if cache.get(f'last-seen-{aluno.user.id}'))

    return {
        'alunos_online_count': alunos_online_count,
        'total_alunos': alunos_professor.count(),
        'total_disciplinas': Disciplina.objects.filter(professor=professor_user).count(),
        'total_turmas': turmas_professor.count(),
    }


# ======================================================================
# Gestão de Indicadores (Administrador): totais do sistema, professores
# e a visão individual de cada professor
# ======================================================================
def _online(user_ids):
    """Quantos destes usuários foram vistos nos últimos minutos (marcação no cache)."""
    return sum(1 for uid in user_ids if cache.get(f'last-seen-{uid}'))


def _contagem(queryset, campo):
    """{valor do campo: quantidade} numa única consulta (evita um COUNT por professor)."""
    return dict(queryset.values(campo).annotate(n=Count('pk', distinct=True)).values_list(campo, 'n'))


def totais_do_sistema():
    from academico.models import Aula, AulaLida, Instituicao, AreaConhecimento, Tutorial
    from questoes.models import Questao, Questionario, TentativaQuestionario
    from quiz.models import PartidaQuiz, Participacao

    usuarios = User.objects.all()
    admins = usuarios.filter(Q(is_superuser=True) | Q(is_staff=True) | Q(tipo_usuario='ADMIN'))
    aulas = Aula.objects.all()
    questionarios = Questionario.objects.all()
    return {
        'usuarios': usuarios.count(),
        'online': _online(usuarios.values_list('id', flat=True)),
        'professores': usuarios.filter(tipo_usuario='PROFESSOR').count(),
        'alunos': usuarios.filter(tipo_usuario='ALUNO').count(),
        'administradores': admins.count(),
        'instituicoes': Instituicao.objects.count(),
        'areas': AreaConhecimento.objects.count(),
        'turmas': Turma.objects.count(),
        'disciplinas': Disciplina.objects.count(),
        'aulas': aulas.count(),
        'aulas_publicadas': aulas.filter(publicado=True).count(),
        'leituras': AulaLida.objects.count(),
        'questoes': Questao.objects.count(),
        'questionarios': questionarios.count(),
        'questionarios_aplicados': questionarios.filter(tentativas__finalizado=True).distinct().count(),
        'entregas': TentativaQuestionario.objects.filter(finalizado=True).count(),
        'partidas': PartidaQuiz.objects.count(),
        'partidas_encerradas': PartidaQuiz.objects.filter(estado=PartidaQuiz.ENCERRADA).count(),
        'participacoes_quiz': Participacao.objects.count(),
        'tutoriais': Tutorial.objects.count(),
    }


def resumo_professores():
    """Professores cadastrados com um resumo rápido de cada um (ordem alfabética)."""
    from academico.models import Aula
    from questoes.models import Questao, Questionario
    from quiz.models import PartidaQuiz

    disciplinas = _contagem(Disciplina.objects.all(), 'professor')
    turmas = _contagem(Turma.objects.all(), 'professor')
    alunos = _contagem(Aluno.objects.filter(turmas__isnull=False), 'turmas__professor')
    aulas = _contagem(Aula.objects.all(), 'disciplina__professor')
    questoes = _contagem(Questao.objects.all(), 'disciplina__professor')
    questionarios = _contagem(Questionario.objects.all(), 'criador')
    partidas = _contagem(PartidaQuiz.objects.all(), 'criador')
    lista = []
    for prof in User.objects.filter(tipo_usuario='PROFESSOR').order_by('first_name', 'last_name', 'username'):
        lista.append({
            'usuario': prof,
            'nome': prof.get_full_name() or prof.username,
            'disciplinas': disciplinas.get(prof.pk, 0),
            'turmas': turmas.get(prof.pk, 0),
            'alunos': alunos.get(prof.pk, 0),
            'aulas': aulas.get(prof.pk, 0),
            'questoes': questoes.get(prof.pk, 0),
            'questionarios': questionarios.get(prof.pk, 0),
            'partidas': partidas.get(prof.pk, 0),
            'online': bool(cache.get(f'last-seen-{prof.pk}')),
        })
    return lista


def indicadores_do_professor(prof):
    """Visão individual de um professor para o administrador."""
    from academico.models import Aula, AulaLida, Tutorial
    from questoes.models import Questao, Questionario, TentativaQuestionario
    from quiz.models import PartidaQuiz, Participacao

    turmas = list(Turma.objects.filter(professor=prof).select_related('instituicao')
                  .annotate(n_alunos=Count('alunos_na_turma', distinct=True),
                            n_disciplinas=Count('disciplinas', distinct=True))
                  .order_by('-ano', 'nome'))
    alunos = Aluno.objects.filter(turmas__professor=prof).distinct()
    aluno_ids = list(alunos.values_list('pk', flat=True))
    user_ids = list(alunos.values_list('user_id', flat=True))

    disciplinas = []
    for d in (Disciplina.objects.filter(professor=prof)
              .annotate(n_aulas=Count('aulas', distinct=True),
                        n_publicadas=Count('aulas', filter=Q(aulas__publicado=True), distinct=True),
                        n_questoes=Count('questoes', distinct=True))
              .prefetch_related('turmas').order_by('nome')):
        alunos_d = Aluno.objects.filter(turmas__disciplinas=d).distinct().count()
        leituras = AulaLida.objects.filter(aula__disciplina=d, aula__publicado=True).count()
        possivel = d.n_publicadas * alunos_d
        disciplinas.append({
            'disciplina': d, 'aulas': d.n_aulas, 'publicadas': d.n_publicadas, 'questoes': d.n_questoes,
            'turmas': [t.nome for t in d.turmas.all()], 'alunos': alunos_d, 'leituras': leituras,
            'progresso': round(100 * leituras / possivel) if possivel else None,
        })

    from questoes.views import _dados_notas
    questionarios = []
    for q in Questionario.objects.filter(criador=prof).order_by('-data_criacao'):
        finalizadas = list(q.tentativas.filter(finalizado=True).values_list('nota_obtida', flat=True))
        _, resumo = _dados_notas(q, 'nome')
        questionarios.append({
            'questionario': q, 'situacao': {'antes': 'Agendado', 'encerrado': 'Encerrado'}.get(q.situacao(), 'Aberto'),
            'publico': resumo['total'], 'responderam': resumo['responderam'],
            'participacao': resumo['percentual'] if resumo['total'] else None,
            'entregas': len(finalizadas),
            'media': (sum(float(n) for n in finalizadas) / len(finalizadas)) if finalizadas else None,
            'nota_maxima': float(q.nota_total),
        })

    partidas = list(PartidaQuiz.objects.filter(criador=prof)
                    .annotate(n_participantes=Count('participacoes', distinct=True), n_questoes=Count('itens', distinct=True))
                    .order_by('-criada_em'))

    questoes = Questao.objects.filter(disciplina__professor=prof)
    por_tipo = dict(questoes.values_list('tipo').annotate(n=Count('pk')))
    tipos = [(rot, por_tipo.get(cod, 0)) for cod, rot in Questao.TIPO_CHOICES]

    leram = AulaLida.objects.filter(aluno_id__in=aluno_ids, aula__disciplina__professor=prof).values('aluno').distinct().count()
    entregaram = (TentativaQuestionario.objects.filter(questionario__criador=prof, finalizado=True, aluno_id__in=user_ids)
                  .values('aluno').distinct().count())
    jogaram = Participacao.objects.filter(partida__criador=prof, aluno_id__in=user_ids).values('aluno').distinct().count()
    total_alunos = len(aluno_ids)
    pct = lambda n: round(100 * n / total_alunos) if total_alunos else None

    aulas = Aula.objects.filter(disciplina__professor=prof)
    return {
        'professor': prof,
        'online': bool(cache.get(f'last-seen-{prof.pk}')),
        'numeros': {
            'disciplinas': len(disciplinas),
            'turmas': len(turmas),
            'alunos': total_alunos,
            'alunos_online': _online(user_ids),
            'aulas': aulas.count(),
            'aulas_publicadas': aulas.filter(publicado=True).count(),
            'questoes': questoes.count(),
            'questionarios': len(questionarios),
            'entregas': sum(q['entregas'] for q in questionarios),
            'partidas': len(partidas),
            'participacoes_quiz': sum(p.n_participantes for p in partidas),
            'tutoriais': Tutorial.objects.filter(professor=prof).count(),
            'leituras': AulaLida.objects.filter(aula__disciplina__professor=prof).count(),
        },
        'participacao': [
            {'rotulo': 'Leram ao menos uma aula', 'qtd': leram, 'pct': pct(leram)},
            {'rotulo': 'Entregaram ao menos um questionário', 'qtd': entregaram, 'pct': pct(entregaram)},
            {'rotulo': 'Jogaram ao menos um quiz ao vivo', 'qtd': jogaram, 'pct': pct(jogaram)},
        ],
        'disciplinas': disciplinas,
        'turmas': turmas,
        'questionarios': questionarios,
        'partidas': partidas,
        'questoes_por_tipo': tipos,
    }
