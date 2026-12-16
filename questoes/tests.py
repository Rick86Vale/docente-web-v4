from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from acesso import services as acesso
from acesso.models import LiberacaoProfessor
from questoes.models import Questionario

User = get_user_model()


class RevisaoPelaListagemTest(TestCase):
    """Botão Liberar/Bloquear revisão nos cartões de Questionários Assíncronos."""

    def setUp(self):
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.qz = Questionario.objects.create(titulo='Revisão Redes', criador=self.prof)
        self.client.force_login(self.prof)
        self.url = reverse('alternar_revisao_questionario', args=[self.qz.uuid])

    def test_liberar_e_bloquear(self):
        lista = self.client.get(reverse('listar_questionarios'))
        self.assertContains(lista, 'Liberar revisão')
        self.assertContains(lista, 'class="qz-acoes"')
        r = self.client.post(self.url, {'liberar': '1', 'disciplina': '7'})
        self.assertRedirects(r, reverse('listar_questionarios') + f'?disciplina=7#q-{self.qz.uuid}',
                             fetch_redirect_response=False)
        self.qz.refresh_from_db()
        self.assertTrue(self.qz.liberar_revisao)
        self.assertContains(self.client.get(reverse('listar_questionarios')), 'Bloquear revisão')
        self.client.post(self.url, {'liberar': '0'})
        self.qz.refresh_from_db()
        self.assertFalse(self.qz.liberar_revisao)

    def test_so_post_e_so_o_dono(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        self.assertEqual(self.client.post(self.url, {'liberar': '1'}).status_code, 404)
        self.qz.refresh_from_db()
        self.assertFalse(self.qz.liberar_revisao)


class AplicacaoEmSalaTest(TestCase):
    """Aplicar em sala: cópia aberta agora com os mesmos parâmetros, painel da aula, original intacto."""

    def setUp(self):
        import datetime
        from django.utils import timezone
        from academico.models import Aluno, Disciplina, Turma
        from questoes.models import Alternativa, Questao, QuestaoQuestionario

        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.turma = Turma.objects.create(nome='2º A', professor=self.prof)
        self.ana = User.objects.create_user('ana', password='x', tipo_usuario='ALUNO', first_name='Ana')
        self.beto = User.objects.create_user('beto', password='x', tipo_usuario='ALUNO', first_name='Beto')
        for u in (self.ana, self.beto):
            Aluno.objects.create(user=u).turmas.add(self.turma)

        self.q1 = Questao.objects.create(disciplina=disc, tipo='MULTIPLA_ESCOLHA', enunciado='Camada de rede?', criador=self.prof)
        self.certa = Alternativa.objects.create(questao=self.q1, texto='Rede', correta=True)
        Alternativa.objects.create(questao=self.q1, texto='Física', correta=False)
        self.q2 = Questao.objects.create(disciplina=disc, tipo='DISSERTATIVA', enunciado='Explique o TCP.', criador=self.prof)
        # Original agendado para a semana que vem (assíncrono), com duração e revisão liberada
        agora = timezone.now()
        self.original = Questionario.objects.create(
            titulo='Prova Redes', disciplina=disc, criador=self.prof, duracao_minutos=40, liberar_revisao=True,
            data_inicio=agora + datetime.timedelta(days=7), data_fim=agora + datetime.timedelta(days=8))
        QuestaoQuestionario.objects.create(questionario=self.original, questao=self.q1, nota=6)
        QuestaoQuestionario.objects.create(questionario=self.original, questao=self.q2, nota=4)
        self.original.turmas.add(self.turma)
        self.client.force_login(self.prof)

    def test_botoes_e_tela_de_aplicar(self):
        lista = self.client.get(reverse('listar_questionarios'))
        self.assertContains(lista, 'Aplicar em sala')
        self.assertNotContains(lista, 'do-questionario')                           # nada da ponte para o quiz
        r = self.client.get(reverse('aplicar_em_sala', args=[self.original.uuid]))
        self.assertContains(r, '40 min')
        self.assertContains(r, 'Nota máxima')
        self.assertEqual(r.context['turmas_marcadas'], {self.turma.pk})
        self.assertEqual(r.context['janela'], 50)                                  # 40 + 5 -> 50

    def test_fluxo_completo_e_original_intacto(self):
        from django.utils import timezone
        from questoes.models import TentativaQuestionario

        r = self.client.post(reverse('aplicar_em_sala', args=[self.original.uuid]),
                             {'turmas': [self.turma.pk], 'janela': '50'})
        apl = Questionario.objects.get(aplicacao_de=self.original)
        self.assertRedirects(r, reverse('painel_sala', args=[apl.uuid]))
        self.assertEqual((apl.duracao_minutos, apl.liberar_revisao, apl.situacao()), (40, True, 'aberto'))
        self.assertEqual([(i.questao_id, i.nota) for i in apl.itens.order_by('pk')], [(self.q1.pk, 6), (self.q2.pk, 4)])
        self.assertAlmostEqual((apl.data_fim - timezone.now()).total_seconds() / 60, 50, delta=1)
        self.assertContains(self.client.get(reverse('listar_questionarios')), 'Painel da aula')

        # Aluna responde pelo fluxo normal do questionário
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('listar_questionarios_aluno')), apl.titulo)
        self.assertEqual(self.client.get(reverse('responder_questionario', args=[apl.uuid])).status_code, 200)
        self.client.post(reverse('responder_questionario', args=[apl.uuid]),
                         {f'questao_{self.q1.pk}': self.certa.pk, f'dissertativa_{self.q2.pk}': 'Orientado à conexão.'})
        self.assertTrue(TentativaQuestionario.objects.get(questionario=apl, aluno=self.ana).finalizado)

        # Painel da aula: Ana entregou (dissertativa a corrigir), Beto não iniciou
        self.client.force_login(self.prof)
        self.assertContains(self.client.get(reverse('painel_sala', args=[apl.uuid])), 'Painel da aula')
        d = self.client.get(reverse('api_sala', args=[apl.uuid])).json()
        self.assertEqual(d['contagem'], {'nao_iniciou': 1, 'respondendo': 0, 'entregou': 1})
        ana = next(a for a in d['alunos'] if a['nome'] == 'Ana')
        self.assertEqual((ana['estado'], ana['pendentes']), ('entregou', 1))

        # Prorrogar e encerrar
        fim = Questionario.objects.get(pk=apl.pk).data_fim
        self.client.post(reverse('prorrogar_sala', args=[apl.uuid]))
        self.assertAlmostEqual((Questionario.objects.get(pk=apl.pk).data_fim - fim).total_seconds(), 600, delta=2)
        self.client.post(reverse('encerrar_sala', args=[apl.uuid]))
        self.assertEqual(Questionario.objects.get(pk=apl.pk).situacao(), 'encerrado')
        self.assertEqual(self.client.get(reverse('api_sala', args=[apl.uuid])).json()['situacao'], 'encerrado')

        # Original: mesmo agendamento, sem tentativas, mesmas questões
        orig = Questionario.objects.get(pk=self.original.pk)
        self.assertEqual((orig.data_inicio, orig.data_fim), (self.original.data_inicio, self.original.data_fim))
        self.assertFalse(orig.tentativas.exists())
        self.assertEqual(orig.itens.count(), 2)
        self.assertContains(self.client.get(reverse('listar_questionarios')), 'Aplicar em sala')

    def test_permissoes(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        self.assertEqual(self.client.get(reverse('aplicar_em_sala', args=[self.original.uuid])).status_code, 404)
        self.client.force_login(self.ana)
        self.client.post(reverse('aplicar_em_sala', args=[self.original.uuid]), {'turmas': [self.turma.pk]})
        self.assertFalse(Questionario.objects.filter(aplicacao_de=self.original).exists())
        # painel só para aplicações (não para o questionário comum)
        self.client.force_login(self.prof)
        self.assertEqual(self.client.get(reverse('painel_sala', args=[self.original.uuid])).status_code, 404)
        # turma de outro professor é ignorada
        alheia = __import__('academico.models', fromlist=['Turma']).Turma.objects.create(nome='X', professor=outro)
        self.client.post(reverse('aplicar_em_sala', args=[self.original.uuid]), {'turmas': [alheia.pk]})
        self.assertFalse(Questionario.objects.filter(aplicacao_de=self.original).exists())
