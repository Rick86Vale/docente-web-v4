# Path: core/tests.py
"""Menu do professor (Avaliações, Disciplinas, Tutoriais, Criar, Gestão), home e entrada dos planos de aula."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from acesso import services as acesso
from acesso.models import LiberacaoProfessor
from academico.models import Disciplina


class MenuProfessorTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR', first_name='Rita')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(nome='Redes de Computadores', professor=self.prof)
        self.client.force_login(self.prof)

    def test_novas_raizes_e_submenus(self):
        r = self.client.get(reverse('index'))
        html = r.content.decode()
        posicoes = [html.index(f'</i> {raiz}') for raiz in ('Avaliações', 'Disciplinas', 'Tutoriais', 'Criar', 'Gestão')]
        self.assertEqual(posicoes, sorted(posicoes))  # "Disciplinas" logo depois de "Avaliações"
        # Avaliações reúne banco de questões, provas, questionários assíncronos e quiz ao vivo
        for url in ('listar_questoes', 'provas:listar', 'provas:criar', 'listar_questionarios', 'quiz:listar', 'quiz:criar'):
            self.assertContains(r, f'href="{reverse(url)}"')
        # Disciplinas: as disciplinas criadas, listadas no próprio menu
        self.assertContains(r, '<ul class="dropdown-menu disciplinas">')
        self.assertContains(r, 'Minhas disciplinas (1)')
        self.assertContains(r, reverse('detalhes_disciplina', args=[self.disc.uuid]))
        # Tutoriais: tutoriais criados e guia de Markdown
        self.assertContains(r, 'Tutoriais criados')
        self.assertContains(r, f'href="{reverse("guia_markdown")}"')
        # Criar: + Novo plano de aula
        self.assertContains(r, '+ Novo plano de aula')
        # Gestão: "Disciplinas" só abre a listagem (sem cascata), Registro de Notas e Planos de Aula
        self.assertNotContains(r, 'class="cascata"')
        gestao = html[html.index('</i> Gestão'):]
        self.assertIn(f'<a href="{reverse("listar_disciplinas")}" class=""><i class="fas fa-book"></i> Disciplinas</a>', gestao)
        self.assertNotIn(reverse('detalhes_disciplina', args=[self.disc.uuid]), gestao[:gestao.index('</ul>')])
        self.assertContains(r, f'href="{reverse("registro_notas:painel")}"')
        self.assertContains(r, 'Planos de Aula')

    def test_correcao_pelo_celular_no_menu_avaliacoes(self):
        r = self.client.get(reverse('index'))
        html = r.content.decode()
        avaliacoes = html[html.index('</i> Avaliações'):html.index('</i> Disciplinas')]
        self.assertIn('Correção de provas', avaliacoes)
        # Visível em qualquer aparelho: no computador, o leitor mostra o QR Code para abrir no celular
        self.assertIn(f'<li><a href="{reverse("provas:leitor")}" class=""><i class="fas fa-camera"></i> Corrigir pelo celular</a></li>', avaliacoes)
        r = self.client.get(reverse('provas:leitor'))
        self.assertContains(r, f'<a href="{reverse("provas:leitor")}" class="atual"><i class="fas fa-camera"></i> Corrigir pelo celular</a>')

    def test_menu_disciplinas_fica_ativo_na_pagina_de_disciplinas(self):
        r = self.client.get(reverse('listar_disciplinas'))
        self.assertContains(r, 'dropdown-toggle ativo" aria-haspopup="true" aria-expanded="false">\n                    <i class="fas fa-book" aria-hidden="true"></i> Disciplinas')

    def test_planos_de_aula_abre_o_modulo(self):
        r = self.client.get(reverse('planos:inicio'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'Estamos trabalhando nisto')
        self.assertContains(r, 'class="atual"><i class="fas fa-clipboard-list"></i> Planos de Aula')
        self.assertContains(r, f'href="{reverse("planos:novo")}"')

    def test_home_do_professor_apresenta_os_planos_de_aula(self):
        r = self.client.get(reverse('index'))
        self.assertContains(r, 'id="hp-painel-8"')
        self.assertContains(r, 'alinhados à BNCC')
        self.assertContains(r, f'href="{reverse("planos:ajuda")}"')
        r = self.client.get(reverse('area_professor'))
        self.assertContains(r, 'Novo plano de aula')

    def test_aluno_nao_ve_o_menu_do_professor(self):
        aluno = get_user_model().objects.create_user('ana', password='x', tipo_usuario='ALUNO')
        self.client.force_login(aluno)
        r = self.client.get(reverse('index'))
        self.assertNotContains(r, '</i> Avaliações')
        self.assertNotContains(r, '+ Novo plano de aula')
