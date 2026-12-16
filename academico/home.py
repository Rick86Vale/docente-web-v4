# Path: academico/home.py
"""
Dados das páginas iniciais (home) de cada perfil.

As views só escolhem o template; tudo o que a home mostra é montado aqui, em
consultas somente de leitura. Nenhuma regra de negócio é alterada.
"""
from django.db.models import Count, Q
from django.utils import timezone

from .models import Aluno, AulaLida, Aula, Aviso, Disciplina, Evento, Turma, Tutorial


# ==========================================
# PROFESSOR
# ==========================================
def contexto_home_professor(user):
    from questoes.models import Questao, Questionario

    disciplinas = Disciplina.objects.filter(professor=user)
    turmas = Turma.objects.filter(professor=user)
    aulas = Aula.objects.filter(disciplina__professor=user)
    alunos = Aluno.objects.filter(turmas__in=turmas).distinct()
    questionarios = Questionario.objects.filter(criador=user)
    agora = timezone.now()

    resumo = {
        "disciplinas": disciplinas.count(),
        "aulas": aulas.count(),
        "aulas_publicadas": aulas.filter(publicado=True).count(),
        "turmas": turmas.count(),
        "alunos": alunos.count(),
        "questoes": Questao.objects.filter(criador=user).count(),
        "questionarios": questionarios.count(),
        "questionarios_abertos": questionarios.filter(data_inicio__lte=agora, data_fim__gte=agora).count(),
        "provas": user.provas.count(),
        "versoes_provas": sum(user.provas.values_list('num_versoes', flat=True)),
        "registros_notas": user.registros_notas.count(),
    }

    # "Primeiros passos": o caminho mínimo para um aluno conseguir estudar.
    turmas_com_disciplina = turmas.filter(disciplinas__isnull=False).distinct()
    passos = [
        {"titulo": "Crie uma disciplina", "feito": resumo["disciplinas"] > 0,
         "detalhe": "É onde ficam as aulas e o banco de questões.", "url": "criar_disciplina"},
        {"titulo": "Publique pelo menos uma aula", "feito": resumo["aulas_publicadas"] > 0,
         "detalhe": "Só aulas publicadas aparecem para os alunos.", "url": "selecionar_disciplina_para_aula"},
        {"titulo": "Crie uma turma e vincule disciplinas", "feito": turmas_com_disciplina.exists(),
         "detalhe": "Informe a instituição no próprio cadastro da turma.", "url": "criar_turma"},
        {"titulo": "Matricule os alunos", "feito": resumo["alunos"] > 0,
         "detalhe": "Compartilhe o código de convite da turma.", "url": "listar_turmas"},
    ]
    passos_feitos = sum(p["feito"] for p in passos)

    return {
        "resumo": resumo,
        "passos": passos,
        "passos_feitos": passos_feitos,
        "passos_total": len(passos),
        "onboarding_completo": passos_feitos == len(passos),
        "turmas": turmas.select_related("instituicao")
                        .annotate(n_alunos=Count("alunos_na_turma", distinct=True),
                                  n_disciplinas=Count("disciplinas", distinct=True))
                        .order_by("-ano", "nome")[:6],
        "disciplinas_recentes": disciplinas.select_related("area")
                                           .annotate(n_aulas=Count("aulas", distinct=True),
                                                     n_publicadas=Count("aulas", filter=Q(aulas__publicado=True), distinct=True))
                                           .order_by("-data_atualizacao")[:5],
    }


# ==========================================
# ALUNO
# ==========================================
def questionarios_disponiveis_para(aluno):
    """
    Questionários atribuídos às turmas do aluno. Se o professor restringiu o
    questionário a alunos específicos (ExcecaoAlunoQuestionario), só aparece para eles.
    """
    from questoes.models import Questionario

    qs = Questionario.objects.filter(turmas__in=aluno.turmas.all()).distinct()
    restritos = qs.filter(excecoes_alunos__isnull=False).distinct()
    liberados_para_mim = restritos.filter(excecoes_alunos__aluno=aluno, excecoes_alunos__ativo=True)
    return qs.exclude(pk__in=restritos.values("pk")) | qs.filter(pk__in=liberados_para_mim.values("pk"))


def tutoriais_visiveis_para(user):
    """Regra única de visibilidade dos tutoriais (lista, detalhe e home):
    - administração (staff): todos;
    - professor: só os que ele criou (liberados ou rascunho);
    - aluno: só os LIBERADOS cujo autor é professor de alguma turma em que o aluno está.
    Rascunhos (liberado=False) nunca aparecem para alunos."""
    if not user.is_authenticated:
        return Tutorial.objects.none()
    if user.is_staff:
        return Tutorial.objects.all()
    if getattr(user, "tipo_usuario", None) == "PROFESSOR":
        return Tutorial.objects.filter(professor=user)
    professores = Turma.objects.filter(alunos_na_turma__user=user).values("professor")
    return Tutorial.objects.filter(liberado=True, professor__in=professores)


def contexto_home_aluno(user):
    from questoes.models import TentativaQuestionario

    aluno = Aluno.objects.filter(user=user).prefetch_related("turmas").first()
    if not aluno:
        return {"aluno": None, "turmas": [], "disciplinas": []}

    turmas = aluno.turmas.select_related("instituicao").order_by("-ano", "nome")
    disciplinas = (Disciplina.objects.filter(turmas__in=turmas).distinct()
                   .select_related("professor")
                   .annotate(n_publicadas=Count("aulas", filter=Q(aulas__publicado=True), distinct=True))
                   .order_by("nome"))
    lidas_por_disciplina = dict(
        AulaLida.objects.filter(aluno=aluno, aula__publicado=True)
        .values_list("aula__disciplina").annotate(n=Count("id"))
    )
    for d in disciplinas:
        d.n_lidas = lidas_por_disciplina.get(d.pk, 0)
        d.progresso = round(100 * d.n_lidas / d.n_publicadas) if d.n_publicadas else 0

    agora = timezone.now()
    finalizados = set(TentativaQuestionario.objects.filter(aluno=user, finalizado=True)
                      .values_list("questionario_id", flat=True))
    disponiveis = questionarios_disponiveis_para(aluno)
    pendentes = [q for q in disponiveis.filter(data_inicio__lte=agora, data_fim__gte=agora).order_by("data_fim")
                 if q.pk not in finalizados]

    total_publicadas = sum(d.n_publicadas for d in disciplinas)
    total_lidas = sum(d.n_lidas for d in disciplinas)

    return {
        "aluno": aluno,
        "turmas": turmas,
        "disciplinas": disciplinas,
        "pendentes": pendentes[:5],
        "resumo": {
            "turmas": len(turmas),
            "disciplinas": len(disciplinas),
            "aulas_lidas": total_lidas,
            "aulas_publicadas": total_publicadas,
            "progresso": round(100 * total_lidas / total_publicadas) if total_publicadas else 0,
            "pendentes": len(pendentes),
            "concluidos": disponiveis.filter(pk__in=finalizados).count(),
        },
        "avisos": Aviso.objects.filter(turma__in=turmas).select_related("turma")[:4],
        "eventos": Evento.objects.filter(turma__in=turmas, data__gte=timezone.localdate())
                                 .select_related("turma").order_by("data")[:4],
        "tem_tutoriais": tutoriais_visiveis_para(user).exists(),
    }
