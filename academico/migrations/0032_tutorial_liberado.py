from django.db import migrations, models


class Migration(migrations.Migration):
    """Troca `publicado` (sempre forçado a True pelas views) por `liberado`, que controla de fato
    a visibilidade para os alunos. Renomear preserva o valor atual dos tutoriais existentes;
    os novos passam a nascer como rascunho (default False)."""

    dependencies = [
        ('academico', '0031_uuid_publico'),
    ]

    operations = [
        migrations.RenameField(model_name='tutorial', old_name='publicado', new_name='liberado'),
        migrations.AlterField(
            model_name='tutorial',
            name='liberado',
            field=models.BooleanField(default=False, verbose_name='Liberado para alunos'),
        ),
    ]
