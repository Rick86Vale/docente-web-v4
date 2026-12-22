# Path: academico/permissoes.py
"""
Checagens de autorização reutilizadas pelas views de disciplinas e aulas.

O identificador na URL (UUID) não dá acesso a nada: toda view que lê ou altera um registro
de professor passa por uma destas funções.
  - disciplina_do_professor / aula_do_professor: só o professor dono (ou staff). Para qualquer
    outro usuário responde 404, sem revelar que o registro existe.
  - exigir_acesso_a_aula: leitura de aula pelo aluno, que precisa estar matriculado numa
    turma que tenha a disciplina, e a aula precisa estar publicada.
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import Aluno, Aula, Disciplina


def eh_dono_ou_staff(user, professor_id):
    return user.is_authenticated and (user.is_staff or user.pk == professor_id)


class DisciplinaConcluida(Exception):
    """Tentativa de alterar o conteúdo de uma disciplina concluída. O DisciplinaConcluidaMiddleware
    transforma em aviso + volta para "Detalhes da disciplina" (ou JSON 423 em requisições fetch)."""

    def __init__(self, disciplina):
        self.disciplina = disciplina
        super().__init__(f"A disciplina “{disciplina.nome}” está concluída.")


def exigir_disciplina_editavel(disciplina):
    if disciplina.concluida:
        raise DisciplinaConcluida(disciplina)


def disciplina_do_professor(request, pk, editar=False):
    """editar=True: também recusa (DisciplinaConcluida) se a disciplina estiver concluída."""
    disciplina = get_object_or_404(Disciplina, pk=pk)
    if not eh_dono_ou_staff(request.user, disciplina.professor_id):
        raise Http404
    if editar:
        exigir_disciplina_editavel(disciplina)
    return disciplina


def aula_do_professor(request, pk, editar=False):
    """editar=True: também recusa (DisciplinaConcluida) se a disciplina da aula estiver concluída."""
    aula = get_object_or_404(Aula.objects.select_related("disciplina"), pk=pk)
    if not eh_dono_ou_staff(request.user, aula.disciplina.professor_id):
        raise Http404
    if editar:
        exigir_disciplina_editavel(aula.disciplina)
    return aula


def aluno_matriculado_na_disciplina(user, disciplina):
    return Aluno.objects.filter(user=user, turmas__disciplinas=disciplina).exists()


def exigir_acesso_a_aula(request, aula):
    """Retorna True se o usuário é autor (professor dono/staff); False se é aluno com acesso."""
    if eh_dono_ou_staff(request.user, aula.disciplina.professor_id):
        return True
    if not aluno_matriculado_na_disciplina(request.user, aula.disciplina):
        raise Http404
    if not aula.publicado:
        raise PermissionDenied("Esta aula ainda não foi publicada.")
    exigir_conteudo_disponivel(aula.disciplina)
    return False


def exigir_conteudo_disponivel(disciplina):
    """Aluno: se o professor da disciplina está sem acesso há mais de 90 dias, o conteúdo fica suspenso
    (o LiberacaoMiddleware mostra a página explicativa)."""
    from acesso.excecoes import ConteudoSuspenso
    from acesso.services import alunos_bloqueados
    if alunos_bloqueados(disciplina.professor_id):
        raise ConteudoSuspenso(professor=disciplina.professor, disciplina=disciplina)


def eh_professor_ou_staff(user):
    """Telas exclusivas de professor (o Admin/staff também acessa)."""
    return user.is_authenticated and (user.is_staff or user.tipo_usuario == "PROFESSOR")
