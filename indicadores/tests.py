# indicadores/tests.py
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from academico.models import Aula, Disciplina
from indicadores.armazenamento import calcular

User = get_user_model()
MIDIA = tempfile.mkdtemp(prefix='dw-midia-teste-')


@override_settings(MEDIA_ROOT=MIDIA, MEDIA_URL='/media/')
class GestaoDadosTest(TestCase):
    def setUp(self):
        cache.clear()
        os.makedirs(os.path.join(MIDIA, 'aulas'), exist_ok=True)
        for nome, tamanho in (('a.png', 3000), ('b.png', 5000), ('orfa.png', 700)):
            with open(os.path.join(MIDIA, 'aulas', nome), 'wb') as f:
                f.write(b'x' * tamanho)
        self.rita = User.objects.create_user('rita', password='x', tipo_usuario='PROFESSOR')
        self.caio = User.objects.create_user('caio', password='x', tipo_usuario='PROFESSOR')
        self.redes = Disciplina.objects.create(nome='Redes', professor=self.rita)
        self.redes2 = Disciplina.objects.create(nome='Redes (cópia)', professor=self.caio)
        Aula.objects.create(disciplina=self.redes, titulo='TCP', conteudo='![a](/media/aulas/a.png) ![b](/media/aulas/b.png) ' + 'texto ' * 500)
        Aula.objects.create(disciplina=self.redes2, titulo='TCP', conteudo='![b](/media/aulas/b.png)')   # clone usa a mesma imagem
        self.admin = User.objects.create_user('chefe', password='x', tipo_usuario='ADMIN', is_staff=True)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MIDIA, ignore_errors=True)

    def test_imagens_atribuidas_e_sem_uso(self):
        r = calcular()
        self.assertEqual(r['total_midia'], 8700)
        self.assertEqual([s['arquivo'] for s in r['sem_uso']], ['aulas/orfa.png'])
        por_prof = {p['usuario'].username: p for p in r['professores']}
        self.assertEqual(por_prof['rita']['imagens'], 3000 + 2500)       # b.png dividida com o clone
        self.assertEqual(por_prof['caio']['imagens'], 2500)
        self.assertEqual(por_prof['rita']['compartilhadas'], 1)
        self.assertEqual(sum(p['imagens'] for p in r['professores']), 8000)   # soma bate com o que é usado
        self.assertGreater(por_prof['rita']['cat']['disciplinas'], por_prof['caio']['cat']['disciplinas'])   # mais texto, mais espaço
        disc = {d['disciplina'].nome: d for d in r['disciplinas']}
        self.assertEqual(disc['Redes']['n_imagens'], 2)

    def test_dados_do_banco_somam_o_tamanho_das_tabelas(self):
        r = calcular()
        self.assertEqual(r['total_dados'], sum(c['bytes'] for c in r['categorias']))
        self.assertGreater(r['total_dados'], 0)

    def test_pagina_so_para_administrador(self):
        url = reverse('gestao_dados')
        self.client.force_login(self.rita)
        self.assertNotEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.admin)
        r = self.client.get(url, {'sem_uso': '1'})
        self.assertEqual(r.status_code, 200)
        for texto in ('GESTÃO DE DADOS', 'Por professor', 'Por disciplina', 'Por questionário', 'Por usuário', 'aulas/orfa.png'):
            self.assertContains(r, texto)
        self.assertContains(self.client.get(reverse('dashboard_indicadores')), reverse('gestao_dados'))
        self.assertContains(r, 'Dados (total)')
        pagina = self.client.get(reverse('indicadores_professor', args=[self.rita.uuid]))
        self.assertContains(pagina, 'Espaço ocupado')
        self.assertContains(pagina, 'Dados (soma das áreas)')
        espaco = pagina.context['espaco']
        self.assertLessEqual(abs(espaco['dados'] - sum(espaco['cat'].values())), len(espaco['cat']))   # soma das áreas (arredondamento)
