# acesso/models.py
"""Liberação de acesso dos professores.

Hoje a liberação é manual (feita pelo administrador). O campo `origem` e o histórico
(com `valor`) deixam o caminho pronto para pagamentos por Pix/cartão: um futuro módulo de
pagamento só precisa chamar acesso.services.liberar(..., origem='pix', valor=...).
"""
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

DIAS_TESTE = 15
DIAS_MENSAL = 30
DIAS_TRIMESTRAL = 90
# Professor impedido há mais que isto: os alunos dele perdem o acesso às aulas
DIAS_CARENCIA_ALUNOS = 90
# Janelas de aviso ao administrador antes do vencimento (mensal e trimestral)
AVISO_DIAS = 5
AVISO_ULTIMO_DIA = 1
# Aviso mostrado a cada login quando restam estes dias ou menos de acesso (professores e alunos)
AVISO_LOGIN_DIAS = 8


def fim_do_prazo(inicio, dias):
    """O prazo conta só dias inteiros: termina às 23:59:59 (fuso do Django) do dia `data de início + dias`.
    Ex.: liberado em 12/12/2026 (a qualquer hora) por 30 dias -> vale até 11/01/2027 23:59:59."""
    dia_final = timezone.localdate(inicio) + timedelta(days=dias)
    return timezone.make_aware(datetime.combine(dia_final, time(23, 59, 59)), timezone.get_current_timezone())


class LiberacaoProfessor(models.Model):
    NAO_LIBERADO = 'nao_liberado'
    TESTE = 'teste'
    MENSAL = 'mensal'
    TRIMESTRAL = 'trimestral'
    BLOQUEADO = 'bloqueado'
    MODALIDADES = [
        (NAO_LIBERADO, 'Não liberado'),
        (TESTE, f'Teste ({DIAS_TESTE} dias a partir do primeiro uso)'),
        (MENSAL, f'Mensal ({DIAS_MENSAL} dias)'),
        (TRIMESTRAL, f'Trimestral ({DIAS_TRIMESTRAL} dias)'),
        (BLOQUEADO, 'Bloqueado'),
    ]
    DURACAO = {TESTE: DIAS_TESTE, MENSAL: DIAS_MENSAL, TRIMESTRAL: DIAS_TRIMESTRAL}
    ORIGENS = [('manual', 'Manual (administrador)'), ('pix', 'Pix'), ('cartao', 'Cartão'), ('sistema', 'Sistema')]

    professor = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='liberacao')
    modalidade = models.CharField(max_length=20, choices=MODALIDADES, default=NAO_LIBERADO)
    origem = models.CharField(max_length=20, choices=ORIGENS, default='manual')
    liberado_em = models.DateTimeField(null=True, blank=True, help_text="Quando a liberação/renovação atual foi feita.")
    primeiro_acesso_em = models.DateTimeField(null=True, blank=True, help_text="Primeiro uso real (só conta no modo teste).")
    inicio_em = models.DateTimeField(null=True, blank=True, help_text="Início efetivo do período atual.")
    expira_em = models.DateTimeField(null=True, blank=True)
    impedido_desde = models.DateTimeField(null=True, blank=True, help_text="Desde quando o professor está sem acesso.")
    observacao = models.CharField(max_length=255, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    atualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='+')

    class Meta:
        verbose_name = 'Liberação de professor'
        verbose_name_plural = 'Liberações de professores'

    def __str__(self):
        return f'{self.professor} — {self.get_modalidade_display()}'

    NOMES_CURTOS = {NAO_LIBERADO: 'Não liberado', TESTE: 'Teste', MENSAL: 'Mensal', TRIMESTRAL: 'Trimestral',
                    BLOQUEADO: 'Bloqueado'}

    @property
    def nome_modalidade(self):
        return self.NOMES_CURTOS.get(self.modalidade, self.modalidade)

    # ---------------- Situação calculada ----------------
    def aguardando_primeiro_uso(self):
        return self.modalidade == self.TESTE and self.expira_em is None

    def expirado(self, agora=None):
        agora = agora or timezone.now()
        return self.modalidade in self.DURACAO and self.expira_em is not None and agora > self.expira_em

    def liberado(self, agora=None):
        """Pode usar o sistema agora? (teste aguardando o primeiro uso também conta como liberado)."""
        if self.modalidade not in self.DURACAO:
            return False
        return self.aguardando_primeiro_uso() or not self.expirado(agora)

    def situacao(self, agora=None):
        """'ativo', 'aguardando' (teste sem primeiro uso), 'expirado', 'bloqueado' ou 'nao_liberado'."""
        if self.modalidade in (self.BLOQUEADO, self.NAO_LIBERADO):
            return self.modalidade
        if self.aguardando_primeiro_uso():
            return 'aguardando'
        return 'expirado' if self.expirado(agora) else 'ativo'

    def inicio_impedimento(self, agora=None):
        """Desde quando está sem acesso (None se está liberado)."""
        if self.liberado(agora):
            return None
        if self.expirado(agora):
            return self.impedido_desde or self.expira_em
        return self.impedido_desde or self.atualizado_em

    def dias_impedido(self, agora=None):
        inicio = self.inicio_impedimento(agora)
        return (( agora or timezone.now()) - inicio).days if inicio else 0

    def alunos_bloqueados(self, agora=None):
        """Os alunos perdem o acesso às aulas quando o professor está impedido há mais de 90 dias."""
        inicio = self.inicio_impedimento(agora)
        return bool(inicio and (agora or timezone.now()) - inicio > timedelta(days=DIAS_CARENCIA_ALUNOS))

    def alunos_bloqueados_em(self, agora=None):
        inicio = self.inicio_impedimento(agora)
        return inicio + timedelta(days=DIAS_CARENCIA_ALUNOS) if inicio else None

    def dias_restantes(self, agora=None):
        """Dias de calendário até o último dia válido (0 = hoje é o último dia; vale até 23:59:59).
        Só por datas: a hora atual não muda a conta."""
        if self.expira_em is None or not self.liberado(agora):
            return None
        hoje = timezone.localdate(agora or timezone.now())
        return max(0, (timezone.localdate(self.expira_em) - hoje).days)

    def alerta(self, agora=None):
        """Aviso de vencimento para o administrador (só mensal e trimestral): '1dia', '5dias' ou None."""
        if self.modalidade not in (self.MENSAL, self.TRIMESTRAL):
            return None
        dias = self.dias_restantes(agora)
        if dias is None:
            return None
        if dias <= AVISO_ULTIMO_DIA:
            return '1dia'
        if dias <= AVISO_DIAS:
            return '5dias'
        return None


class HistoricoLiberacao(models.Model):
    ACOES = [
        ('liberar', 'Liberou'), ('renovar', 'Renovou'), ('alterar', 'Alterou a modalidade'),
        ('bloquear', 'Bloqueou'), ('primeiro_uso', 'Primeiro uso (início do teste)'), ('inicial', 'Liberação inicial'),
    ]
    liberacao = models.ForeignKey(LiberacaoProfessor, on_delete=models.CASCADE, related_name='historico')
    acao = models.CharField(max_length=20, choices=ACOES)
    modalidade = models.CharField(max_length=20, choices=LiberacaoProfessor.MODALIDADES)
    origem = models.CharField(max_length=20, choices=LiberacaoProfessor.ORIGENS, default='manual')
    inicio_em = models.DateTimeField(null=True, blank=True)
    expira_em = models.DateTimeField(null=True, blank=True)
    # Reservado para pagamentos (Pix/cartão): valor pago e identificador da transação
    valor = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    referencia_pagamento = models.CharField(max_length=120, blank=True)
    observacao = models.CharField(max_length=255, blank=True)
    feito_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='+')
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em', '-pk']
        verbose_name = 'Histórico de liberação'
        verbose_name_plural = 'Históricos de liberação'
