from django.contrib import admin

from .models import Atividade, Nota, Periodo, RegistroNotas


class PeriodoInline(admin.TabularInline):
    model = Periodo
    extra = 0


@admin.register(RegistroNotas)
class RegistroNotasAdmin(admin.ModelAdmin):
    list_display = ('disciplina', 'turma', 'regime', 'professor')
    list_filter = ('regime',)
    inlines = [PeriodoInline]


@admin.register(Atividade)
class AtividadeAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'registro', 'periodo', 'tipo', 'origem', 'nota_maxima', 'peso', 'contabilizar')
    list_filter = ('origem', 'tipo')


@admin.register(Nota)
class NotaAdmin(admin.ModelAdmin):
    list_display = ('atividade', 'aluno', 'valor', 'automatica')
