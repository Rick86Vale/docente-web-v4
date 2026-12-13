# Path: usuarios/context_processors.py


def user_role(request):
    """
    Adiciona variáveis de contexto para identificar o papel do usuário.
    """
    from .papeis import eh_administrador
    if request.user.is_authenticated:
        return {
            'is_admin': eh_administrador(request.user),
            'is_professor': request.user.tipo_usuario == 'PROFESSOR',
            'is_aluno': request.user.tipo_usuario == 'ALUNO',
        }
    return {
        'is_admin': False, 
        'is_professor': False, 
        'is_aluno': False
    }

# Menu direto para as disciplinas
def disciplinas_navbar(request):
    if not request.user.is_authenticated:
        return {'navbar_disciplinas': []}

    # IMPORTAÇÃO LOCAL: Evita erro de carregamento antecipado do Django
    from academico.models import Disciplina, Aluno

    tipo_usuario = getattr(request.user, 'tipo_usuario', None)
    
    if request.user.is_staff or tipo_usuario == 'PROFESSOR':
        disciplinas = Disciplina.objects.filter(professor=request.user).order_by('nome')
    elif tipo_usuario == 'ALUNO':
        perfil_aluno = Aluno.objects.filter(user=request.user).first()
        if perfil_aluno:
            turmas = perfil_aluno.turmas.all()
            disciplinas = Disciplina.objects.filter(turmas__in=turmas).distinct().order_by('nome')
        else:
            disciplinas = []
    else:
        disciplinas = []

    return {'navbar_disciplinas': disciplinas}