# indicadores/services.py
from django.db.models import Count, Q
from django.core.cache import cache
from academico.models import Turma, Disciplina, Aluno
from django.contrib.auth import get_user_model

User = get_user_model()

def get_dashboard_indicadores():
    # 1. Total de usuários on-line no sistema inteiro (ativos nos últimos 5 minutos)
    todos_usuarios = User.objects.all()
    total_online_geral = sum(1 for u in todos_usuarios if cache.get(f'last-seen-{u.id}'))

    # Filtra apenas os usuários que são PROFESSORES
    professores = User.objects.filter(tipo_usuario='PROFESSOR').annotate(
        num_disciplinas=Count('disciplina', distinct=True)
    )
    
    for prof in professores:
        total_turmas = Turma.objects.filter(
            Q(disciplinas__professor=prof) | Q(instituicao__professor=prof)
        ).distinct().count()
        prof.total_turmas_impactadas = total_turmas
        
        total_alunos = Aluno.objects.filter(
            turmas__in=Turma.objects.filter(
                Q(disciplinas__professor=prof) | Q(instituicao__professor=prof)
            )
        ).distinct().count()
        prof.total_alunos_impactados = total_alunos

    return {
        'total_online_geral': total_online_geral,
        'professores': professores,
        'total_professores_geral': User.objects.filter(tipo_usuario='PROFESSOR').count(),
        'total_disciplinas_geral': Disciplina.objects.count(),
        'total_alunos_geral': Aluno.objects.count(),
        'total_turmas_geral': Turma.objects.count(),
    }


def get_dashboard_data():
    """Retorna um dicionário com todos os indicadores."""
    return {
        'total_disciplinas': Disciplina.objects.count(),
        'total_alunos': Aluno.objects.count(),
        'turmas_com_alunos': Turma.objects.annotate(n_alunos=Count('alunos_na_turma')),
    }


def get_indicadores_professor(professor_user):
    # 1. Turmas vinculadas às disciplinas deste professor ou à instituição dele
    turmas_professor = Turma.objects.filter(
        Q(disciplinas__professor=professor_user) | Q(instituicao__professor=professor_user)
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