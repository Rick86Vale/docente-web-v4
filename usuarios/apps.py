from django.apps import AppConfig


class UsuariosConfig(AppConfig):
    name = 'usuarios'

    def ready(self):
        from . import autenticacao  # noqa: F401  (registra os sinais do limite de tentativas de login)
