"""
Identificador público (UUID) para os modelos que aparecem nas URLs.
3 etapas, para preservar os registros existentes:
  1. cria o campo aceitando nulo (sem unique);
  2. gera um UUID diferente para cada registro existente;
  3. torna o campo obrigatório, único e com default uuid4 para os novos.
A chave primária numérica não muda (FKs, admin e backups continuam iguais).
"""
import uuid

from django.db import migrations, models

MODELOS = ["provamestra", "versaoprova"]


def preencher_uuids(apps, schema_editor):
    for nome in MODELOS:
        Modelo = apps.get_model("provas", nome)
        for obj in Modelo.objects.filter(uuid__isnull=True).only("pk"):
            Modelo.objects.filter(pk=obj.pk).update(uuid=uuid.uuid4())


class Migration(migrations.Migration):

    dependencies = [("provas", "0001_initial")]

    operations = [
        migrations.AddField("provamestra", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("versaoprova", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.RunPython(preencher_uuids, migrations.RunPython.noop),
        migrations.AlterField("provamestra", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("versaoprova", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
    ]
