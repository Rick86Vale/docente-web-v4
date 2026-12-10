# Path: usuarios/models.py

from django.contrib.auth.models import AbstractUser
import uuid
from django.db import models
from django.conf import settings


class CustomUser(AbstractUser):
    """
    Modelo de usuário customizado.
    """
    # Identificador público usado nas URLs (evita expor o ID sequencial)
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")
    TIPO_USUARIO_CHOICES = (
        ('ADMIN', 'Administrador'),      # Para quem cuida do sistema
        ('PROFESSOR', 'Professor'),      # Para quem cria aulas/conteúdo
        ('ALUNO', 'Aluno'),              # Para quem consome aulas
    )

    tipo_usuario = models.CharField(
        max_length=20, 
        choices=TIPO_USUARIO_CHOICES, 
        default='ALUNO',
        verbose_name="Tipo de Usuário"
    )

    def __str__(self):
        return f"{self.username} ({self.get_tipo_usuario_display()})"


class ConfiguracaoBackup(models.Model):
    FREQUENCIA_CHOICES = [
        ('diario', 'A cada 24 horas'),
        ('semanal', '1 vez por semana'),
        ('nunca', 'Manual (Apenas sob demanda)'),
    ]
    
    professor = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='config_backup')
    frequencia = models.CharField(max_length=20, choices=FREQUENCIA_CHOICES, default='nunca')
    ultimo_backup = models.DateTimeField(null=True, blank=True)
    
    def __str__(self):
        return f"Backup de {self.professor.username} ({self.get_frequencia_display()})"