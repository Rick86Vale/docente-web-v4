# Path: planos/migrations/0002_bncc_inicial.py
from django.db import migrations


def carregar(apps, schema_editor):
    from planos.bncc_inicial import registros
    Habilidade = apps.get_model('planos', 'HabilidadeBNCC')
    for r in registros():
        Habilidade.objects.update_or_create(codigo=r['codigo'], professor=None, defaults=r)


def remover(apps, schema_editor):
    apps.get_model('planos', 'HabilidadeBNCC').objects.filter(professor__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('planos', '0001_initial')]
    operations = [migrations.RunPython(carregar, remover)]
