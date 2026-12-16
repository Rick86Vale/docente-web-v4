from django.contrib import admin
from .models import CorrecaoFolha, ItemVersao, Prova, VersaoProva


class VersaoInline(admin.TabularInline):
    model = VersaoProva
    extra = 0
    readonly_fields = ('codigo', 'numero', 'semente')


@admin.register(Prova)
class ProvaAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'titulo', 'criador', 'num_versoes', 'total_questoes', 'modo_variacao', 'criada_em')
    search_fields = ('codigo', 'titulo')
    readonly_fields = ('codigo', 'semente')
    inlines = [VersaoInline]


@admin.register(ItemVersao)
class ItemVersaoAdmin(admin.ModelAdmin):
    list_display = ('versao', 'posicao', 'identificador_questao', 'comum', 'letra_correta')
    list_filter = ('comum',)


@admin.register(CorrecaoFolha)
class CorrecaoFolhaAdmin(admin.ModelAdmin):
    list_display = ('versao', 'aluno', 'matricula', 'nota', 'acertos', 'erros', 'brancos', 'anuladas', 'professor', 'criada_em')
    search_fields = ('versao__codigo', 'aluno', 'matricula')
    readonly_fields = ('criada_em',)
