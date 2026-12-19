# Path: planos/admin.py
from django.contrib import admin

from .models import DiaSemAula, EtapaPlano, HabilidadeBNCC, HorarioAula, Periodo, PlanoAula, RecursoPlano


class EtapaInline(admin.TabularInline):
    model = EtapaPlano
    extra = 0


class RecursoInline(admin.TabularInline):
    model = RecursoPlano
    extra = 0


@admin.register(PlanoAula)
class PlanoAulaAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'disciplina', 'turma', 'data', 'situacao', 'professor')
    list_filter = ('situacao', 'metodologia')
    search_fields = ('titulo', 'objetivos')
    inlines = [EtapaInline, RecursoInline]
    filter_horizontal = ('habilidades',)


@admin.register(HabilidadeBNCC)
class HabilidadeBNCCAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'tipo', 'etapa', 'componente', 'professor')
    list_filter = ('tipo', 'etapa')
    search_fields = ('codigo', 'descricao')


admin.site.register(HorarioAula)
admin.site.register(DiaSemAula)
admin.site.register(Periodo)
