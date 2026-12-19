from django.apps import AppConfig


class AcessoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'acesso'
    verbose_name = 'Liberação de acesso dos professores'

    def ready(self):
        from . import sinais  # noqa: F401  (aviso de acesso a cada login)
