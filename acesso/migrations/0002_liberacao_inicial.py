"""Professores que já usavam o sistema recebem uma liberação MENSAL a partir da migração,
para não serem barrados de surpresa. O administrador ajusta depois (e recebe os avisos de 5 e 1 dia)."""
from datetime import datetime, time, timedelta

from django.db import migrations
from django.utils import timezone


def _fim_do_dia(inicio, dias):
    dia = timezone.localdate(inicio) + timedelta(days=dias)
    return timezone.make_aware(datetime.combine(dia, time(23, 59, 59)), timezone.get_current_timezone())


def criar(apps, schema_editor):
    User = apps.get_model('usuarios', 'CustomUser')
    Lib = apps.get_model('acesso', 'LiberacaoProfessor')
    Hist = apps.get_model('acesso', 'HistoricoLiberacao')
    agora = timezone.now()
    for prof in User.objects.filter(tipo_usuario='PROFESSOR'):
        if Lib.objects.filter(professor=prof).exists():
            continue
        lib = Lib.objects.create(professor=prof, modalidade='mensal', origem='sistema', liberado_em=agora,
                                 inicio_em=agora, expira_em=_fim_do_dia(agora, 30),
                                 observacao='Liberação inicial (professor já cadastrado)')
        Hist.objects.create(liberacao=lib, acao='inicial', modalidade='mensal', origem='sistema',
                            inicio_em=agora, expira_em=lib.expira_em, observacao=lib.observacao)


class Migration(migrations.Migration):
    # usuarios.0003: o campo tipo_usuario precisa existir (banco novo, testes)
    dependencies = [('acesso', '0001_initial'), ('usuarios', '0003_alter_customuser_tipo_usuario')]
    operations = [migrations.RunPython(criar, migrations.RunPython.noop)]
