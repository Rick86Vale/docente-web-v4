"""Prazos passam a contar só por dias: vencimentos já gravados vão para 23:59:59 do mesmo dia (fuso do Django)."""
from datetime import datetime, time

from django.db import migrations
from django.utils import timezone


def _fim_do_dia(valor):
    dia = timezone.localdate(valor)
    return timezone.make_aware(datetime.combine(dia, time(23, 59, 59)), timezone.get_current_timezone())


def ajustar(apps, schema_editor):
    for nome in ('LiberacaoProfessor', 'HistoricoLiberacao'):
        Modelo = apps.get_model('acesso', nome)
        for obj in Modelo.objects.exclude(expira_em__isnull=True):
            Modelo.objects.filter(pk=obj.pk).update(expira_em=_fim_do_dia(obj.expira_em))


class Migration(migrations.Migration):
    dependencies = [('acesso', '0002_liberacao_inicial')]
    operations = [migrations.RunPython(ajustar, migrations.RunPython.noop)]
