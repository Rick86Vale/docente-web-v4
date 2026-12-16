# Path: usuarios/context_processors.py


def user_role(request):
    """
    Adiciona variáveis de contexto para identificar o papel do usuário.
    """
    from .papeis import eh_administrador
    if request.user.is_authenticated:
        admin = eh_administrador(request.user)
        return {
            'is_admin': admin,
            'is_professor': request.user.tipo_usuario == 'PROFESSOR',
            'is_aluno': request.user.tipo_usuario == 'ALUNO',
            **nivel_do_usuario(request.user, admin),
        }
    return {
        'is_admin': False,
        'is_professor': False,
        'is_aluno': False,
        'nivel_css': '', 'nivel_anel': '', 'nivel_nome': '', 'nivel_perfil': '',
    }


def nivel_do_usuario(user, admin=None):
    """Nível do perfil (static/css/niveis.css): aluno básico, professor avançado,
    administrador avançado com visual próprio (preto/grafite)."""
    from .papeis import eh_administrador
    if admin is None:
        admin = eh_administrador(user)
    if admin:
        return {'nivel_css': 'nivel-admin', 'nivel_anel': 'anel-admin', 'nivel_nome': 'Avançado', 'nivel_perfil': 'Administração'}
    if getattr(user, 'tipo_usuario', None) == 'PROFESSOR':
        return {'nivel_css': 'nivel-avancado', 'nivel_anel': 'anel-avancado', 'nivel_nome': 'Avançado', 'nivel_perfil': 'Professor'}
    return {'nivel_css': 'nivel-basico', 'nivel_anel': 'anel-basico', 'nivel_nome': 'Básico', 'nivel_perfil': 'Aluno'}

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