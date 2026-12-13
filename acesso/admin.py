from django.contrib import admin
from .models import HistoricoLiberacao, LiberacaoProfessor


class HistoricoInline(admin.TabularInline):
    model = HistoricoLiberacao
    extra = 0
    readonly_fields = [f.name for f in HistoricoLiberacao._meta.fields]
    can_delete = False


@admin.register(LiberacaoProfessor)
class LiberacaoProfessorAdmin(admin.ModelAdmin):
    list_display = ('professor', 'modalidade', 'origem', 'primeiro_acesso_em', 'expira_em', 'impedido_desde')
    list_filter = ('modalidade', 'origem')
    search_fields = ('professor__username', 'professor__first_name', 'professor__last_name', 'professor__email')
    inlines = [HistoricoInline]
