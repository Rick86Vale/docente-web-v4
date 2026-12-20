import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from acesso import services as acesso
from acesso.models import LiberacaoProfessor
from academico.models import Aluno, Disciplina, Turma
from questoes.models import ExcecaoAlunoQuestionario, Questao, QuestaoQuestionario, Questionario, TentativaQuestionario
from quiz.models import ItemPartida, Participacao, PartidaQuiz

from .calculo import calcular
from .models import Atividade, Nota, RegistroNotas
from .sincronizacao import sincronizar

User = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR', first_name='Rita')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.turma = Turma.objects.create(nome='2º A', professor=self.prof)
        self.turma.disciplinas.add(self.disc)
        self.ana = User.objects.create_user('ana', password='x', tipo_usuario='ALUNO', first_name='Ana')
        self.beto = User.objects.create_user('beto', password='x', tipo_usuario='ALUNO', first_name='Beto')
        self.al_ana = Aluno.objects.create(user=self.ana)
        self.al_beto = Aluno.objects.create(user=self.beto)
        for a in (self.al_ana, self.al_beto):
            a.turmas.add(self.turma)
        self.reg = RegistroNotas.objects.create(professor=self.prof, disciplina=self.disc, turma=self.turma)
        self.reg.ajustar_periodos(4)
        self.p1, self.p2 = list(self.reg.periodos.order_by('ordem'))[:2]
        self.client.login(username='prof', password='x')

    def boletim(self):
        return calcular(self.reg, [self.al_ana, self.al_beto], sincronizar(self.reg))

    def media(self, periodo_idx, aluno_idx):
        return self.boletim()['periodos'][periodo_idx]['linhas'][aluno_idx]['media']

    def questionario(self, valores=(Decimal('2'), Decimal('3')), **kw):
        q = Questionario.objects.create(titulo=kw.pop('titulo', 'Lista TCP'), criador=self.prof, disciplina=self.disc, **kw)
        for i, v in enumerate(valores):
            questao = Questao.objects.create(disciplina=self.disc, tipo='DISSERTATIVA', enunciado=f'Q{i}', criador=self.prof)
            QuestaoQuestionario.objects.create(questionario=q, questao=questao, nota=v)
        q.turmas.add(self.turma)
        return q


class ConfiguracaoTest(Base):
    def test_menus_do_professor_e_do_aluno(self):
        r = self.client.get(reverse('registro_notas:painel'))
        self.assertContains(r, 'Registro de Notas')
        self.client.login(username='ana', password='x')
        r = self.client.get(reverse('registro_notas:minhas_notas'))
        self.assertContains(r, reverse('registro_notas:minhas_notas'))

    def test_criar_registro_pelo_painel(self):
        disc2 = Disciplina.objects.create(nome='Banco de Dados', professor=self.prof)
        self.turma.disciplinas.add(disc2)
        r = self.client.post(reverse('registro_notas:painel'),
                             {'combinacao': f'{self.turma.uuid}|{disc2.uuid}', 'regime': 'TRIMESTRAL', 'quantidade': '3'})
        novo = RegistroNotas.objects.get(disciplina=disc2)
        self.assertRedirects(r, reverse('registro_notas:registro', args=[novo.uuid]))
        self.assertEqual(list(novo.periodos.values_list('nome', flat=True)), ['1º Trimestre', '2º Trimestre', '3º Trimestre'])
        self.assertEqual(novo.periodo_atual.ordem, 1)

    def test_trocar_regime_renomeia_e_reduzir_move_atividades(self):
        self.p2.nome = 'Etapa especial'
        self.p2.save()
        ultimo = self.reg.periodos.get(ordem=4)
        atv = Atividade.objects.create(registro=self.reg, periodo=ultimo, titulo='Trabalho')
        dados = {'regime': 'TRIMESTRAL', 'quantidade': '3', 'escala': '10', 'peso_prova': '50', 'calculo_prova': 'JUNTO',
                 'ausente_conta_zero': 'on', 'periodo_atual': str(self.p1.pk), f'nome_{self.p2.pk}': 'Etapa especial'}
        for p in self.reg.periodos.all():
            dados.setdefault(f'nome_{p.pk}', p.nome)
        r = self.client.post(reverse('registro_notas:configurar', args=[self.reg.uuid]), dados)
        self.assertEqual(r.status_code, 302)
        nomes = list(self.reg.periodos.order_by('ordem').values_list('nome', flat=True))
        self.assertEqual(nomes, ['1º Trimestre', 'Etapa especial', '3º Trimestre'])
        atv.refresh_from_db()
        self.assertEqual(atv.periodo.ordem, 3)

    def test_outro_professor_nao_acessa(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.login(username='outro', password='x')
        self.assertEqual(self.client.get(reverse('registro_notas:registro', args=[self.reg.uuid])).status_code, 404)
        self.assertEqual(self.client.get(reverse('registro_notas:configurar', args=[self.reg.uuid])).status_code, 404)


class NotasManuaisTest(Base):
    def test_lancar_notas_e_media_ponderada(self):
        a1 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Lista 01', nota_maxima=10)
        a2 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Trabalho', nota_maxima=20, peso=2)
        url = reverse('registro_notas:registro', args=[self.reg.uuid])
        r = self.client.post(url, {'p': '1', f'n_{a1.pk}_{self.al_ana.pk}': '8', f'n_{a2.pk}_{self.al_ana.pk}': '15,5',
                                   f'n_{a1.pk}_{self.al_beto.pk}': '11', f'n_{a2.pk}_{self.al_beto.pk}': 'abc'})
        self.assertRedirects(r, url + '?p=1')
        self.assertEqual(Nota.objects.get(atividade=a2, aluno=self.al_ana).valor, Decimal('15.50'))
        self.assertFalse(Nota.objects.filter(aluno=self.al_beto).exists())   # 11 > 10 e "abc": recusadas
        # Ana: (8×1 + 7,75×2) / 3 = 7,83
        self.assertEqual(self.media(0, 0), Decimal('7.83'))
        # Beto sem notas, mas as atividades já têm notas lançadas → contam zero
        self.assertEqual(self.media(0, 1), Decimal('0.00'))

    def test_em_branco_nao_conta_zero_quando_desligado(self):
        a1 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Lista 01')
        Nota.objects.create(atividade=a1, aluno=self.al_ana, valor=6)
        self.reg.ausente_conta_zero = False
        self.reg.save()
        self.assertIsNone(self.media(0, 1))

    def test_prova_sempre_conta_na_media(self):
        atv = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Lista')
        prova = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Prova 1', tipo=Atividade.PROVA, peso=2)
        Nota.objects.create(atividade=atv, aluno=self.al_ana, valor=8)
        Nota.objects.create(atividade=prova, aluno=self.al_ana, valor=5)
        self.assertEqual(self.media(0, 0), Decimal('6.00'))          # junto: (8×1 + 5×2) / 3
        self.reg.calculo_prova, self.reg.peso_prova = RegistroNotas.PROVA_PERCENTUAL, 40
        self.reg.save()
        self.assertEqual(self.media(0, 0), Decimal('6.80'))          # 8×0,6 + 5×0,4
        prova.contabilizar = False                                    # só sai se o professor tirar
        prova.save()
        self.assertEqual(self.media(0, 0), Decimal('8.00'))

    def test_nova_prova_ja_vem_na_media(self):
        r = self.client.get(reverse('registro_notas:atividade_nova', args=[self.reg.uuid]) + '?tipo=prova')
        self.assertTrue(r.context['form'].initial['contabilizar'])
        self.assertEqual(r.context['form'].initial['tipo'], Atividade.PROVA)

    def test_media_geral_dos_periodos(self):
        a1 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='L1')
        a2 = Atividade.objects.create(registro=self.reg, periodo=self.p2, titulo='L2')
        Nota.objects.create(atividade=a1, aluno=self.al_ana, valor=6)
        Nota.objects.create(atividade=a2, aluno=self.al_ana, valor=9)
        self.assertEqual(self.boletim()['geral'][0]['final'], Decimal('7.50'))

    def test_incluir_aluno_novo_mostra_credencial(self):
        r = self.client.post(reverse('registro_notas:adicionar_aluno', args=[self.reg.uuid]),
                             {'nome': 'Caio', 'sobrenome': 'Lima', 'p': '1'}, follow=True)
        self.assertTrue(Aluno.objects.filter(user__first_name='Caio', turmas=self.turma).exists())
        self.assertContains(r, 'senha provisória')


class AutomaticasTest(Base):
    def test_questionario_entra_sozinho_com_nota_e_selo(self):
        q = self.questionario()
        TentativaQuestionario.objects.create(questionario=q, aluno=self.ana, nota_obtida=Decimal('4'), finalizado=True)
        TentativaQuestionario.objects.create(questionario=q, aluno=self.beto, nota_obtida=Decimal('1'), finalizado=False)
        b = self.boletim()
        atv = Atividade.objects.get(questionario=q)
        self.assertEqual((atv.origem, atv.nota_maxima, atv.periodo), (Atividade.QUESTIONARIO, Decimal('5.00'), self.p1))
        nota = Nota.objects.get(atividade=atv, aluno=self.al_ana)
        self.assertTrue(nota.automatica)
        self.assertEqual(b['periodos'][0]['linhas'][0]['media'], Decimal('8.00'))      # 4 de 5 → 8 de 10
        # Questionário ainda aberto: o Beto (não entregou) fica pendente, não zero
        self.assertIsNone(b['periodos'][0]['linhas'][1]['media'])
        r = self.client.get(reverse('registro_notas:registro', args=[self.reg.uuid]))
        self.assertContains(r, 'rn-selo questionario')
        self.assertContains(r, '>4,00</span>')                       # nota automática com vírgula

    def test_encerrado_conta_zero_e_nota_corrigida_atualiza(self):
        q = self.questionario(data_inicio=timezone.now() - datetime.timedelta(days=3),
                              data_fim=timezone.now() - datetime.timedelta(days=1))
        t = TentativaQuestionario.objects.create(questionario=q, aluno=self.ana, nota_obtida=Decimal('2'), finalizado=True)
        self.assertEqual(self.media(0, 1), Decimal('0.00'))
        t.nota_obtida = Decimal('5')          # correção da discursiva
        t.save()
        self.assertEqual(self.media(0, 0), Decimal('10.00'))

    def test_periodo_pelas_datas(self):
        hoje = timezone.localdate()
        self.p2.data_inicio, self.p2.data_fim = hoje - datetime.timedelta(days=5), hoje + datetime.timedelta(days=5)
        self.p2.save()
        q = self.questionario(data_fim=timezone.now() + datetime.timedelta(days=1))
        sincronizar(self.reg)
        self.assertEqual(Atividade.objects.get(questionario=q).periodo, self.p2)

    def test_aplicacao_em_sala_soma_no_original(self):
        original = self.questionario()
        copia = self.questionario(titulo='Lista TCP · em sala', aplicacao_de=original)
        TentativaQuestionario.objects.create(questionario=copia, aluno=self.ana, nota_obtida=Decimal('5'), finalizado=True)
        sincronizar(self.reg)
        self.assertEqual(self.reg.atividades.filter(origem=Atividade.QUESTIONARIO).count(), 1)
        self.assertEqual(Nota.objects.get(atividade__questionario=original, aluno=self.al_ana).valor, Decimal('5.00'))

    def test_questionario_para_alunos_selecionados(self):
        q = self.questionario(data_fim=timezone.now() - datetime.timedelta(hours=1))
        ExcecaoAlunoQuestionario.objects.create(questionario=q, aluno=self.al_ana)
        b = self.boletim()
        self.assertEqual(b['periodos'][0]['linhas'][1]['celulas'][0]['situacao'], 'na')
        self.assertIsNone(b['periodos'][0]['linhas'][1]['media'])

    def test_quiz_encerrado_entra_com_acertos(self):
        partida = PartidaQuiz.objects.create(titulo='Revisão', criador=self.prof, disciplina=self.disc,
                                             estado=PartidaQuiz.ENCERRADA, encerrada_em=timezone.now())
        partida.turmas.add(self.turma)
        for i in range(4):
            questao = Questao.objects.create(disciplina=self.disc, tipo='MULTIPLA_ESCOLHA', enunciado=f'Q{i}', criador=self.prof)
            ItemPartida.objects.create(partida=partida, questao=questao, ordem=i)
        Participacao.objects.create(partida=partida, aluno=self.ana, acertos=3)
        self.assertEqual(self.media(0, 0), Decimal('7.50'))
        atv = Atividade.objects.get(partida=partida)
        self.assertEqual((atv.origem, atv.nota_maxima), (Atividade.QUIZ, Decimal('4.00')))
        self.assertEqual(self.media(0, 1), Decimal('0.00'))            # partida encerrada, não jogou

    def test_desligar_importacao_tira_as_automaticas(self):
        self.questionario()
        sincronizar(self.reg)
        self.reg.importar_questionarios = False
        self.reg.save()
        sincronizar(self.reg)
        self.assertFalse(self.reg.atividades.exists())

    def test_automatica_nao_pode_ser_excluida(self):
        q = self.questionario()
        sincronizar(self.reg)
        atv = Atividade.objects.get(questionario=q)
        self.client.post(reverse('registro_notas:atividade_excluir', args=[self.reg.uuid, atv.uuid]))
        self.assertTrue(Atividade.objects.filter(pk=atv.pk).exists())


class EscolhaEMediaTest(Base):
    def test_tirar_e_por_questionario_na_media_pela_tabela(self):
        q = self.questionario()
        TentativaQuestionario.objects.create(questionario=q, aluno=self.ana, nota_obtida=Decimal('5'), finalizado=True)
        a1 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Lista')
        Nota.objects.create(atividade=a1, aluno=self.al_ana, valor=6)
        self.assertEqual(self.media(0, 0), Decimal('8.00'))          # (10 + 6) / 2
        atv = Atividade.objects.get(questionario=q)
        url = reverse('registro_notas:alternar_media', args=[self.reg.uuid, atv.uuid])
        self.assertRedirects(self.client.post(url), reverse('registro_notas:registro', args=[self.reg.uuid]) + '?p=1')
        self.assertEqual(self.media(0, 0), Decimal('6.00'))
        self.client.post(url)
        self.assertEqual(self.media(0, 0), Decimal('8.00'))

    def test_escolher_na_configuracao_quais_contam(self):
        q1, q2 = self.questionario(titulo='Q1'), self.questionario(titulo='Q2')
        sincronizar(self.reg)
        a1, a2 = Atividade.objects.get(questionario=q1), Atividade.objects.get(questionario=q2)
        r = self.client.get(reverse('registro_notas:configurar', args=[self.reg.uuid]))
        self.assertContains(r, f'name="conta_{a1.pk}"')
        dados = {'regime': 'BIMESTRAL', 'quantidade': '4', 'escala': '10', 'peso_prova': '50', 'calculo_prova': 'JUNTO',
                 'periodo_atual': str(self.p1.pk), 'importar_questionarios': 'on', 'automaticas_entram_na_media': 'on',
                 'lista_automaticas': '1', f'conta_{a2.pk}': 'on'}
        self.client.post(reverse('registro_notas:configurar', args=[self.reg.uuid]), dados)
        a1.refresh_from_db(); a2.refresh_from_db()
        self.assertEqual((a1.contabilizar, a2.contabilizar), (False, True))

    def test_novas_automaticas_podem_nascer_fora_da_media(self):
        self.reg.automaticas_entram_na_media = False
        self.reg.save()
        q = self.questionario()
        sincronizar(self.reg)
        self.assertFalse(Atividade.objects.get(questionario=q).contabilizar)


class RelatorioTest(Base):
    def setUp(self):
        super().setUp()
        self.a1 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Trabalho Prático')
        Nota.objects.create(atividade=self.a1, aluno=self.al_ana, valor=Decimal('7.5'))

    def test_relatorio_para_imprimir(self):
        r = self.client.get(reverse('registro_notas:relatorio', args=[self.reg.uuid]))
        self.assertEqual(r.status_code, 200)
        for texto in ('Relatório de notas', 'Trabalho Prático', '7,50', 'Quadro geral', 'Média da turma', 'Imprimir'):
            self.assertContains(r, texto)
        r = self.client.get(reverse('registro_notas:relatorio', args=[self.reg.uuid]), {'periodo': '1', 'conteudo': 'medias'})
        self.assertNotContains(r, 'Trabalho Prático')
        self.assertNotContains(r, 'Quadro geral')

    def test_relatorio_planilha(self):
        r = self.client.get(reverse('registro_notas:relatorio', args=[self.reg.uuid]), {'formato': 'csv'})
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
        texto = r.content.decode('utf-8-sig')
        cab, *linhas = texto.strip().splitlines()
        self.assertIn('1º Bimestre · Trabalho Prático', cab)
        self.assertIn('Média geral', cab)
        self.assertTrue(any(l.startswith('Ana;ana;7,50;7,50') for l in linhas), linhas)

    def test_outro_professor_nao_gera_relatorio(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.login(username='outro', password='x')
        self.assertEqual(self.client.get(reverse('registro_notas:relatorio', args=[self.reg.uuid])).status_code, 404)


class TelasDoProfessorTest(Base):
    def test_ficha_e_progresso_do_aluno_mostram_o_registro(self):
        a1 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Lista Laboratório')
        Nota.objects.create(atividade=a1, aluno=self.al_ana, valor=Decimal('6.5'))
        Nota.objects.create(atividade=a1, aluno=self.al_beto, valor=Decimal('2.25'))
        for url in (reverse('detalhe_aluno', args=[self.al_ana.uuid]),
                    reverse('progresso_aluno_individual', args=[self.turma.uuid, self.al_ana.uuid])):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertContains(r, 'Registro de notas')
            self.assertContains(r, 'Lista Laboratório')
            self.assertContains(r, '6,50')
            self.assertNotContains(r, '2,25')                       # só as notas deste aluno
            self.assertContains(r, reverse('registro_notas:registro', args=[self.reg.uuid]))


class AlunoTest(Base):
    def test_aluno_ve_so_as_proprias_notas(self):
        a1 = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Lista Secreta')
        Nota.objects.create(atividade=a1, aluno=self.al_ana, valor=Decimal('7.25'))
        Nota.objects.create(atividade=a1, aluno=self.al_beto, valor=Decimal('3.75'))
        self.client.login(username='ana', password='x')
        r = self.client.get(reverse('registro_notas:minhas_notas'))
        self.assertContains(r, 'Lista Secreta')
        self.assertContains(r, '7,25')
        self.assertContains(r, 'Lista Secreta')
        self.assertNotContains(r, '3,75')
        self.assertNotContains(r, 'Beto')
        self.assertContains(r, '1º Bimestre')

    def test_registro_oculto_nao_aparece(self):
        self.reg.visivel_aluno = False
        self.reg.save()
        self.client.login(username='ana', password='x')
        r = self.client.get(reverse('registro_notas:minhas_notas'))
        self.assertNotContains(r, 'rn-boletim')
        self.assertContains(r, 'Nenhuma nota publicada')

    def test_aluno_nao_abre_tela_do_professor(self):
        self.client.login(username='ana', password='x')
        r = self.client.get(reverse('registro_notas:registro', args=[self.reg.uuid]))
        self.assertNotEqual(r.status_code, 200)


class BackupTest(Base):
    def test_backup_restaura_atividades_lancadas(self):
        import os
        import tempfile
        from academico import backup
        a1 = Atividade.objects.create(registro=self.reg, periodo=self.p2, titulo='Trabalho Prático')
        Nota.objects.create(atividade=a1, aluno=self.al_ana, valor=9)
        self.questionario()
        sincronizar(self.reg)                    # automática: não vai para o backup
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, 'b.zip')
            backup.exportar(self.prof, caminho)
            self.reg.delete()
            backup.restaurar(self.prof, caminho, simular=False)
        reg = RegistroNotas.objects.get(disciplina=self.disc, turma=self.turma)
        self.assertEqual(reg.periodos.count(), 4)
        atv = reg.atividades.get(titulo='Trabalho Prático')
        self.assertEqual(atv.periodo.ordem, 2)
        self.assertEqual(atv.notas.get().valor, Decimal('9.00'))
        self.assertFalse(reg.atividades.filter(origem=Atividade.QUESTIONARIO).exists())


class HomeEAreaDoProfessorTest(Base):
    def test_home_mostra_recursos_e_area_tem_o_painel(self):
        home = self.client.get(reverse('index'))
        self.assertContains(home, 'Recursos da plataforma')
        self.assertContains(home, 'Registro de notas')
        self.assertContains(home, 'Provas impressas e Central de Impressão')
        self.assertNotContains(home, 'Primeiros passos')
        self.assertContains(home, reverse('area_professor'))          # menu e faixa de boas-vindas
        area = self.client.get(reverse('area_professor'))
        self.assertEqual(area.status_code, 200)
        self.assertContains(area, 'Área do professor')
        self.assertContains(area, 'Registros de notas')
        self.assertNotContains(area, 'O que você pode fazer no Docente Web')

    def test_aluno_nao_entra_na_area_do_professor(self):
        self.client.force_login(self.ana)
        self.assertNotEqual(self.client.get(reverse('area_professor')).status_code, 200)


class EnvioDeNotasTest(Base):
    """"Enviar notas" fecha o período; "Ajuste de notas" reabre com a senha do professor."""

    def setUp(self):
        super().setUp()
        self.atv = Atividade.objects.create(registro=self.reg, periodo=self.p1, titulo='Lista 01', nota_maxima=10)
        Nota.objects.create(atividade=self.atv, aluno=self.al_ana, valor=7)
        self.url = reverse('registro_notas:registro', args=[self.reg.uuid])
        self.enviar = reverse('registro_notas:enviar_notas', args=[self.reg.uuid, 1])
        self.ajuste = reverse('registro_notas:ajuste_notas', args=[self.reg.uuid, 1])

    def test_botao_enviar_aparece_e_envio_fecha_o_periodo(self):
        r = self.client.get(self.url + '?p=1')
        self.assertContains(r, 'Salvar notas de 1º Bimestre')
        self.assertContains(r, f'action="{self.enviar}"')
        self.assertRedirects(self.client.post(self.enviar), self.url + '?p=1')
        self.p1.refresh_from_db()
        self.assertTrue(self.p1.enviado)
        r = self.client.get(self.url + '?p=1')
        self.assertNotContains(r, 'Salvar notas de 1º Bimestre')
        self.assertContains(r, f'href="{self.ajuste}"')
        self.assertContains(r, 'Ajuste de notas')
        self.assertContains(r, ' disabled>')

    def test_periodo_enviado_nao_aceita_notas_nem_mudancas(self):
        self.client.post(self.enviar)
        self.client.post(self.url, {'p': '1', f'n_{self.atv.pk}_{self.al_ana.pk}': '10', f'n_{self.atv.pk}_{self.al_beto.pk}': '5'})
        self.assertEqual(Nota.objects.get(atividade=self.atv, aluno=self.al_ana).valor, Decimal('7.00'))
        self.assertFalse(Nota.objects.filter(aluno=self.al_beto).exists())
        self.client.post(reverse('registro_notas:alternar_media', args=[self.reg.uuid, self.atv.uuid]))
        self.client.post(reverse('registro_notas:atividade_excluir', args=[self.reg.uuid, self.atv.uuid]))
        self.atv.refresh_from_db()
        self.assertTrue(self.atv.contabilizar)
        # Nova atividade não pode ir para o período enviado
        r = self.client.post(reverse('registro_notas:atividade_nova', args=[self.reg.uuid]),
                             {'titulo': 'Extra', 'periodo': self.p1.pk, 'tipo': Atividade.ATIVIDADE, 'nota_maxima': '10', 'peso': '1'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Atividade.objects.filter(titulo='Extra').exists())
        # Os outros períodos continuam abertos
        a2 = Atividade.objects.create(registro=self.reg, periodo=self.p2, titulo='Lista 02')
        self.client.post(self.url, {'p': '2', f'n_{a2.pk}_{self.al_ana.pk}': '9'})
        self.assertEqual(Nota.objects.get(atividade=a2, aluno=self.al_ana).valor, Decimal('9.00'))

    def test_notas_automaticas_ficam_congeladas(self):
        q = self.questionario()
        t = TentativaQuestionario.objects.create(questionario=q, aluno=self.ana, nota_obtida=Decimal('2'), finalizado=True)
        self.client.post(self.enviar)
        t.nota_obtida = Decimal('5')
        t.save()
        novo = self.questionario(titulo='Lista nova')
        sincronizar(self.reg)
        self.assertEqual(Nota.objects.get(atividade__questionario=q, aluno=self.al_ana).valor, Decimal('2.00'))
        self.assertFalse(Atividade.objects.filter(questionario=novo).exists())   # não entra no período fechado
        q.turmas.clear()                                                       # saiu da turma: continua no período enviado
        sincronizar(self.reg)
        self.assertTrue(Atividade.objects.filter(questionario=q).exists())

    def test_aluno_nao_ve_em_andamento_depois_do_envio(self):
        self.client.login(username='ana', password='x')
        self.assertContains(self.client.get(reverse('registro_notas:minhas_notas')), 'em andamento')
        self.client.login(username='prof', password='x')
        self.client.post(self.enviar)
        self.client.login(username='ana', password='x')
        r = self.client.get(reverse('registro_notas:minhas_notas'))
        self.assertNotContains(r, 'em andamento')
        self.assertContains(r, 'notas fechadas')

    def test_ajuste_pede_a_senha_e_reabre(self):
        self.client.post(self.enviar)
        self.assertContains(self.client.get(self.ajuste), 'senha da sua conta')
        r = self.client.post(self.ajuste, {'senha': 'errada'})
        self.assertContains(r, 'Senha incorreta', status_code=400)
        self.p1.refresh_from_db()
        self.assertTrue(self.p1.enviado)
        self.assertRedirects(self.client.post(self.ajuste, {'senha': 'x'}), self.url + '?p=1')
        self.p1.refresh_from_db()
        self.assertFalse(self.p1.enviado)
        self.client.post(self.url, {'p': '1', f'n_{self.atv.pk}_{self.al_ana.pk}': '10'})
        self.assertEqual(Nota.objects.get(atividade=self.atv, aluno=self.al_ana).valor, Decimal('10.00'))

    def test_ajuste_bloqueia_depois_de_muitas_senhas_erradas(self):
        self.client.post(self.enviar)
        for _ in range(5):
            self.client.post(self.ajuste, {'senha': 'errada'})
        r = self.client.post(self.ajuste, {'senha': 'x'})
        self.assertContains(r, 'Muitas senhas erradas')
        self.p1.refresh_from_db()
        self.assertTrue(self.p1.enviado)

    def test_outro_professor_nao_envia(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        self.assertEqual(self.client.post(self.enviar).status_code, 404)
        self.p1.refresh_from_db()
        self.assertFalse(self.p1.enviado)
