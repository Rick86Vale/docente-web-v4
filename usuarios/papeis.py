# Path: usuarios/papeis.py
"""Regra única para saber o papel de um usuário.

Administrador = superusuário, membro da equipe (is_staff) ou conta do tipo ADMIN.
Usada no menu, no tema escuro do administrador e nas views de gestão."""


def eh_administrador(user):
    return bool(user and user.is_authenticated and (
        user.is_superuser or user.is_staff or getattr(user, 'tipo_usuario', None) == 'ADMIN'))


def eh_professor_puro(user):
    """Professor de fato (sem contar a administração): banco de questões, quiz, provas e tutoriais."""
    return bool(user and user.is_authenticated and getattr(user, 'tipo_usuario', None) == 'PROFESSOR')
