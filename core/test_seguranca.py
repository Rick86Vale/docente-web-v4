# Path: core/test_seguranca.py
"""Correções de segurança: matrícula, limite de tentativas, HTML das aulas, liberar tentativa,
quiz do capítulo e abertura de questionário sem data."""
import datetime

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from acesso import services as acesso
from acesso.models import LiberacaoProfessor
from academico.models import Aluno, Aula, Disciplina, Turma, Tutorial
from academico.templatetags.markdown_extras import markdown_filter
from questoes.models import (Alternativa, Questao, Questionario, QuestaoQuestionario, QuizCapitulo,
                             TentativaQuestionario)

User = get_user_model()


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.prof = User.objects.create_user('prof', password='senha-prof-1', tipo_usuario='PROFESSOR', first_name='Rita')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.turma = Turma.objects.create(nome='2º A', professor=self.prof)
        self.turma.disciplinas.add(self.disc)
        self.aluno = User.objects.create_user('ana', password='senha-ana-1', tipo_usuario='ALUNO', first_name='Ana')

    def tearDown(self):
        cache.clear()


class MatriculaTest(Base):
    def url_link(self):
        return reverse('matricular_aluno', args=[self.turma.uuid])

    def matriculado(self, user):
        return Aluno.objects.filter(user=user, turmas=self.turma).exists()

    def test_abrir_o_link_so_mostra_confirmacao(self):
        self.client.force_login(self.aluno)
        r = self.client.get(self.url_link())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Entrar nesta turma')
        self.assertFalse(self.matriculado(self.aluno))
        self.client.post(self.url_link())
        self.assertTrue(self.matriculado(self.aluno))

    def test_professor_nao_entra_pelo_link(self):
        outro = User.objects.create_user('beto', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        self.client.post(self.url_link())
        self.client.post(reverse('matricular_aluno_manual'), {'turma_codigo': self.turma.codigo_convite})
        self.assertFalse(self.matriculado(outro))

    def test_convite_encerrado_recusa_link_e_codigo(self):
        self.turma.convite_ativo = False
        self.turma.save()
        self.client.force_login(self.aluno)
        self.assertNotContains(self.client.get(self.url_link()), 'Entrar nesta turma')
        self.client.post(self.url_link())
        self.client.post(reverse('matricular_aluno_manual'), {'turma_codigo': self.turma.codigo_convite})
        self.assertFalse(self.matriculado(self.aluno))

    def test_codigo_funciona_e_tem_limite_de_tentativas(self):
        self.client.force_login(self.aluno)
        for _ in range(10):
            self.client.post(reverse('matricular_aluno_manual'), {'turma_codigo': 'ZZZZZ'})
        self.client.post(reverse('matricular_aluno_manual'), {'turma_codigo': self.turma.codigo_convite})
        self.assertFalse(self.matriculado(self.aluno))   # bloqueado, mesmo com o código certo
        cache.clear()
        self.client.post(reverse('matricular_aluno_manual'), {'turma_codigo': self.turma.codigo_convite.lower()})
        self.assertTrue(self.matriculado(self.aluno))

    def test_professor_abre_e_encerra_matriculas(self):
        url = reverse('alternar_convite_turma', args=[self.turma.uuid])
        self.client.force_login(self.aluno)
        self.client.post(url)
        self.turma.refresh_from_db()
        self.assertTrue(self.turma.convite_ativo)          # aluno não mexe
        self.client.force_login(self.prof)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.turma.refresh_from_db()
        self.assertFalse(self.turma.convite_ativo)


class LimiteLoginTest(Base):
    def entrar(self, username, senha):
        return self.client.post(reverse('login'), {'username': username, 'password': senha})

    def test_bloqueia_depois_de_5_erros_e_avisa(self):
        for _ in range(5):
            self.entrar('ana', 'errada')
        r = self.entrar('ana', 'senha-ana-1')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(r, 'aguarde 15 minutos')
        # outra conta continua entrando normalmente
        self.entrar('prof', 'senha-prof-1')
        self.assertEqual(self.client.session.get('_auth_user_id'), str(self.prof.pk))

    def test_login_certo_zera_o_contador(self):
        for _ in range(4):
            self.entrar('ana', 'errada')
        self.entrar('ana', 'senha-ana-1')
        self.client.logout()
        for _ in range(4):
            self.entrar('ana', 'errada')
        self.entrar('ana', 'senha-ana-1')
        self.assertEqual(self.client.session.get('_auth_user_id'), str(self.aluno.pk))


class HtmlSeguroTest(Base):
    MALICIOSO = ('<p onclick="roubar()">Oi</p><script>roubar()</script><img src="x.png" onerror="roubar()">'
                 '<a href="javascript:roubar()">link</a><div style="position:fixed;color:red">aviso</div>')

    def test_markdown_remove_scripts_e_mantem_o_conteudo(self):
        html = str(markdown_filter(self.MALICIOSO + '\n\n**negrito** e ![Figura](/media/aulas/a.png){: .pequena }'))
        for proibido in ('<script', 'onclick', 'onerror', 'javascript:', 'position'):
            self.assertNotIn(proibido, html)
        self.assertIn('<strong>negrito</strong>', html)
        self.assertIn('color:red', html)
        self.assertIn('class="pequena"', html)

    def test_tutorial_e_aula_saem_limpos(self):
        tutorial = Tutorial.objects.create(titulo='T', conteudo=self.MALICIOSO, professor=self.prof, liberado=True)
        aula = Aula.objects.create(disciplina=self.disc, titulo='A', conteudo=self.MALICIOSO, ordem=1, publicado=True)
        self.client.force_login(self.prof)
        for url in (reverse('detalhe_tutorial', args=[tutorial.uuid]), reverse('visualizar_aula', args=[aula.uuid])):
            html = self.client.get(url).content.decode()
            self.assertNotIn('roubar()', html, url)


class QuestionarioTest(Base):
    def setUp(self):
        super().setUp()
        Aluno.objects.create(user=self.aluno).turmas.add(self.turma)
        self.q1 = Questao.objects.create(disciplina=self.disc, tipo='MULTIPLA_ESCOLHA', enunciado='Camada do IP?', criador=self.prof)
        self.certa1 = Alternativa.objects.create(questao=self.q1, texto='Rede', correta=True)
        self.errada1 = Alternativa.objects.create(questao=self.q1, texto='Física', correta=False)
        self.q2 = Questao.objects.create(disciplina=self.disc, tipo='MULTIPLA_ESCOLHA', enunciado='Porta do HTTP?', criador=self.prof)
        self.certa2 = Alternativa.objects.create(questao=self.q2, texto='80', correta=True)
        Alternativa.objects.create(questao=self.q2, texto='21', correta=False)
        self.questionario = Questionario.objects.create(titulo='Q1', criador=self.prof, disciplina=self.disc)
        QuestaoQuestionario.objects.create(questionario=self.questionario, questao=self.q1, nota=1)

    def test_liberar_tentativa_so_por_post(self):
        t = TentativaQuestionario.objects.create(questionario=self.questionario, aluno=self.aluno, finalizado=True)
        url = reverse('liberar_tentativa_aluno', args=[self.questionario.uuid, self.aluno.uuid])
        self.client.force_login(self.prof)
        self.assertEqual(self.client.get(url).status_code, 405)
        t.refresh_from_db()
        self.assertTrue(t.finalizado)
        self.client.post(url)
        t.refresh_from_db()
        self.assertFalse(t.finalizado)

    def test_quiz_recusa_alternativa_de_outra_questao(self):
        aula = Aula.objects.create(disciplina=self.disc, titulo='A', conteudo='x', ordem=1, publicado=True)
        quiz = QuizCapitulo.objects.create(titulo='Quiz', aula=aula)
        quiz.questoes.add(self.q1)
        self.client.force_login(self.aluno)
        url = reverse('responder_quiz', args=[quiz.uuid])
        self.client.get(url)
        self.assertEqual(self.client.post(url, {'alternativa_id': self.certa2.pk}).status_code, 404)
        self.client.post(url, {'alternativa_id': self.errada1.pk})
        resposta = quiz.tentativas.get(aluno=self.aluno).respostas_quiz.get()
        self.assertEqual(resposta.alternativa_escolhida, self.errada1)
        self.assertFalse(resposta.correta)

    def salvar(self, **extra):
        dados = {'turmas_selecionadas': [str(self.turma.pk)], 'data_inicio': '', 'data_fim': '', **extra}
        return self.client.post(reverse('detalhe_questionario', args=[self.questionario.uuid]), dados, follow=True)

    def test_sem_abre_em_exige_confirmacao(self):
        self.client.force_login(self.prof)
        r = self.salvar()
        self.assertContains(r, 'Abrir agora')
        self.assertFalse(self.questionario.turmas.exists())          # nada foi salvo
        self.salvar(abrir_agora='on')
        self.assertTrue(self.questionario.turmas.exists())

    def test_com_abre_em_salva_sem_confirmacao(self):
        self.client.force_login(self.prof)
        amanha = (timezone.localtime() + datetime.timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        self.salvar(data_inicio=amanha)
        self.assertTrue(self.questionario.turmas.exists())
        # e o aluno continua sem conseguir abrir antes da hora
        self.client.force_login(self.aluno)
        r = self.client.get(reverse('responder_questionario', args=[self.questionario.uuid]))
        self.assertNotContains(r, 'Camada do IP?')
