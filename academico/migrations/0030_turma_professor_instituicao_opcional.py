"""
Turma deixa de depender de Instituição:
1. adiciona Turma.professor (nulo, temporariamente);
2. preenche com o professor da instituição de cada turma já existente;
3. torna professor obrigatório e instituicao opcional (SET_NULL em vez de CASCADE).
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def preencher_professor(apps, schema_editor):
    Turma = apps.get_model("academico", "Turma")
    for turma in Turma.objects.select_related("instituicao").filter(professor__isnull=True):
        turma.professor_id = turma.instituicao.professor_id
        turma.save(update_fields=["professor"])


class Migration(migrations.Migration):

    dependencies = [
        ("academico", "0029_aula_edicao_concluida"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="turma",
            name="professor",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE, related_name="turmas_professor",
                limit_choices_to={"tipo_usuario": "PROFESSOR"}, to=settings.AUTH_USER_MODEL,
                verbose_name="Professor Responsável",
            ),
        ),
        migrations.RunPython(preencher_professor, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="turma",
            name="professor",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="turmas_professor",
                limit_choices_to={"tipo_usuario": "PROFESSOR"}, to=settings.AUTH_USER_MODEL,
                verbose_name="Professor Responsável",
            ),
        ),
        migrations.AlterField(
            model_name="turma",
            name="instituicao",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="turmas",
                to="academico.instituicao", verbose_name="Instituição",
            ),
        ),
    ]
