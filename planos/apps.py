# Path: planos/apps.py
from django.apps import AppConfig


class PlanosConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'planos'
    verbose_name = 'Planos de aula'
