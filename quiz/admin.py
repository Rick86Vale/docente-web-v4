from django.contrib import admin

from .models import ItemPartida, Participacao, PartidaQuiz, RespostaQuiz


class ItemPartidaInline(admin.TabularInline):
    model = ItemPartida
    extra = 0
    raw_id_fields = ['questao']


@admin.register(PartidaQuiz)
class PartidaQuizAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'criador', 'estado', 'tempo_por_questao', 'criada_em']
    list_filter = ['estado']
    search_fields = ['titulo']
    inlines = [ItemPartidaInline]


@admin.register(Participacao)
class ParticipacaoAdmin(admin.ModelAdmin):
    list_display = ['aluno', 'partida', 'pontos', 'acertos', 'respondidas', 'concluiu_em']
    list_filter = ['partida']


admin.site.register(RespostaQuiz)
