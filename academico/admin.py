# Path: academico/admin.py
# ==========================================
# REGISTRO DOS MODELOS NO DJANGO ADMIN
# ==========================================
from django.contrib import admin as django_admin  # noqa: E402
from academico.models import Disciplina, Instituicao, Turma  # noqa: E402


@django_admin.register(Instituicao)
class InstituicaoAdmin(django_admin.ModelAdmin):
    list_display = ("nome", "professor")
    search_fields = ("nome",)
    list_filter = ("professor",)


@django_admin.register(Disciplina)
class DisciplinaAdmin(django_admin.ModelAdmin):
    list_display = ("codigo", "nome", "area", "professor", "data_atualizacao")
    search_fields = ("codigo", "nome")
    list_filter = ("professor", "area")
    readonly_fields = ("codigo", "data_criacao", "data_atualizacao")


@django_admin.register(Turma)
class TurmaAdmin(django_admin.ModelAdmin):
    list_display = ("nome", "ano", "professor", "instituicao", "codigo_convite")
    search_fields = ("nome", "codigo_convite", "instituicao__nome")
    list_filter = ("professor", "ano", "instituicao")
    filter_horizontal = ("disciplinas",)
    readonly_fields = ("codigo_convite",)
