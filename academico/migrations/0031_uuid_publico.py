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

MODELOS = ["areaconhecimento", "instituicao", "disciplina", "turma", "aula", "comentariocontextual", "aluno", "tutorial", "aviso", "evento"]


def preencher_uuids(apps, schema_editor):
    for nome in MODELOS:
        Modelo = apps.get_model("academico", nome)
        for obj in Modelo.objects.filter(uuid__isnull=True).only("pk"):
            Modelo.objects.filter(pk=obj.pk).update(uuid=uuid.uuid4())


class Migration(migrations.Migration):

    dependencies = [("academico", "0030_turma_professor_instituicao_opcional")]

    operations = [
        migrations.AddField("areaconhecimento", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("instituicao", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("disciplina", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("turma", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("aula", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("comentariocontextual", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("aluno", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("tutorial", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("aviso", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.AddField("evento", "uuid", models.UUIDField(null=True, editable=False, verbose_name="Identificador público")),
        migrations.RunPython(preencher_uuids, migrations.RunPython.noop),
        migrations.AlterField("areaconhecimento", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("instituicao", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("disciplina", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("turma", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("aula", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("comentariocontextual", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("aluno", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("tutorial", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("aviso", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
        migrations.AlterField("evento", "uuid", models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Identificador público")),
    ]
