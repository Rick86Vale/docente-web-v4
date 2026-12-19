# Path: acesso/tests.py
"""Aviso a cada login quando restam 8 dias ou menos de acesso (professores e alunos)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from academico.models import Aluno, Disciplina, Turma

from . import services
from .models import LiberacaoProfessor as L, fim_do_prazo

User = get_user_model()


class AvisoLoginProfessorTest(TestCase):
    def setUp(self):
        self.prof = User.objects.create_user('prof', password='senha-123', tipo_usuario='PROFESSOR')
        services.liberar(self.prof, L.MENSAL)

    def prazo(self, dias):
        L.objects.filter(professor=self.prof).update(expira_em=fim_do_prazo(timezone.now(), dias))

    def entrar(self):
        self.client.logout()
        self.assertTrue(self.client.login(username='prof', password='senha-123'))
        return self.client.get(reverse('index'))

    def test_8_dias_ou_menos_mostra_a_cada_login(self):
        self.prazo(8)
        r = self.entrar()
        self.assertContains(r, 'id="aviso-login"')
        self.assertContains(r, 'Restam 8 dias do seu acesso')
        # só na primeira página depois do login…
        self.assertNotContains(self.client.get(reverse('index')), 'id="aviso-login"')
        # …e de novo no próximo login
        self.assertContains(self.entrar(), 'id="aviso-login"')

    def test_ultimo_dia_e_amanha(self):
        self.prazo(0)
        self.assertContains(self.entrar(), 'Seu acesso vence hoje')
        self.prazo(1)
        self.assertContains(self.entrar(), 'Seu acesso vence amanhã')

    def test_9_dias_ou_teste_sem_inicio_nao_avisa(self):
        self.prazo(9)
        self.assertNotContains(self.entrar(), 'id="aviso-login"')
        services.liberar(self.prof, L.TESTE)  # teste aguardando o primeiro uso: sem data de fim
        self.assertIsNone(services.aviso_login(self.prof))

    def test_aviso_do_canto_nao_duplica_com_o_do_login(self):
        self.prazo(3)
        r = self.entrar()
        self.assertContains(r, 'id="aviso-login"')
        self.assertNotContains(r, 'id="aviso-vencimento"')
        self.assertContains(self.client.get(reverse('index')), 'id="aviso-vencimento"')

    def test_login_pela_tela_de_login(self):
        self.prazo(5)
        self.client.post(reverse('login'), {'username': 'prof', 'password': 'senha-123'})
        self.assertContains(self.client.get(reverse('index')), 'Restam 5 dias do seu acesso')


class AvisoLoginAlunoTest(TestCase):
    def setUp(self):
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR', first_name='Rita', last_name='Souza')
        services.liberar(self.prof, L.MENSAL)
        disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.turma = Turma.objects.create(nome='2º A', professor=self.prof)
        self.turma.disciplinas.add(disc)
        self.aluno = User.objects.create_user('ana', password='senha-123', tipo_usuario='ALUNO')
        Aluno.objects.create(user=self.aluno).turmas.add(self.turma)

    def impedido_ha(self, dias):
        quando = timezone.now() - timedelta(days=dias)
        L.objects.filter(professor=self.prof).update(expira_em=quando, impedido_desde=quando)

    def entrar(self):
        self.client.logout()
        self.assertTrue(self.client.login(username='ana', password='senha-123'))
        return self.client.get(reverse('index'))

    def test_aluno_avisado_quando_faltam_8_dias_ou_menos(self):
        self.impedido_ha(85)  # os alunos perdem o acesso aos 90 dias
        r = self.entrar()
        self.assertContains(r, 'id="aviso-login"')
        self.assertContains(r, 'Restam 5 dias de acesso às suas aulas')
        self.assertContains(r, 'Rita Souza')
        self.assertContains(r, '2º A')

    def test_aluno_sem_aviso(self):
        self.assertNotContains(self.entrar(), 'id="aviso-login"')  # professor liberado
        self.impedido_ha(80)  # faltam 10 dias
        self.assertNotContains(self.entrar(), 'id="aviso-login"')
        self.impedido_ha(95)  # já perdeu o acesso: a própria página de conteúdo suspenso explica
        self.assertIsNone(services.aviso_login(self.aluno))

    def test_administrador_nunca_recebe(self):
        admin = User.objects.create_user('adm', password='x', tipo_usuario='PROFESSOR', is_staff=True, is_superuser=True)
        self.assertIsNone(services.aviso_login(admin))
