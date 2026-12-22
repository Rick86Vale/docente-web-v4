from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from acesso import services as acesso
from acesso.models import LiberacaoProfessor

from . import impressao_visual
from .models import Aula, Disciplina, Instituicao, Turma

User = get_user_model()


class CentralImpressaoTest(TestCase):
    """Central de Impressão: padrão visual e detalhes da capa na apostila e no caderno."""

    def setUp(self):
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR', first_name='Rita')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(
            nome='Redes', professor=self.prof, icone='livro',
            gradiente={'angulo': 135, 'cores': ['#0f766e', '#115e59', '#134e4a']})
        Aula.objects.create(disciplina=self.disc, titulo='Camadas', conteudo='Texto', ordem=1, publicado=True)
        self.inst = Instituicao.objects.create(nome='Escola Técnica Central', professor=self.prof)
        self.turma = Turma.objects.create(nome='2º A Informática', professor=self.prof, instituicao=self.inst)
        self.turma.disciplinas.add(self.disc)
        Turma.objects.create(nome='3º B', professor=self.prof).disciplinas.add(self.disc)
        self.client.login(username='prof', password='x')

    def test_detalhes_tem_so_o_botao_da_central(self):
        r = self.client.get(reverse('detalhes_disciplina', args=[self.disc.pk]))
        self.assertContains(r, reverse('central_impressao', args=[self.disc.uuid]))
        self.assertNotContains(r, reverse('apostila_disciplina', args=[self.disc.uuid]))
        self.assertNotContains(r, reverse('caderno_questoes_disciplina', args=[self.disc.uuid]))

    def test_central_lista_estilos_instituicao_e_turmas(self):
        r = self.client.get(reverse('central_impressao', args=[self.disc.uuid]))
        self.assertEqual(r.status_code, 200)
        for chave, _, _ in impressao_visual.ESTILOS:
            self.assertContains(r, f'value="{chave}"')
        self.assertContains(r, 'Escola Técnica Central')
        self.assertContains(r, '2º A Informática')

    def test_sem_escolhas_capa_fica_como_antes_com_icone_e_cores(self):
        r = self.client.get(reverse('apostila_disciplina', args=[self.disc.uuid]))
        html = r.content.decode()
        self.assertIn('estilo-gradiente', html)
        self.assertIn('--v-c1:#0f766e', html)
        self.assertIn('class="capa-icone"', html)
        self.assertNotIn('capa-instituicao', html)
        self.assertIn('<dt>Turmas</dt>', html)           # lista de turmas original
        self.assertIn('2º A Informática, 3º B', html)

    def test_instituicao_turma_e_estilo_na_apostila_e_no_caderno(self):
        q = {'estilo': 'ondas', 'instituicao': str(self.inst.uuid), 'turma': str(self.turma.uuid)}
        for nome in ('apostila_disciplina', 'caderno_questoes_disciplina'):
            html = self.client.get(reverse(nome, args=[self.disc.uuid]), q).content.decode()
            self.assertIn('estilo-ondas', html, nome)
            self.assertIn('<strong class="capa-instituicao">Escola Técnica Central</strong>', html, nome)
            self.assertIn('<dt>Turma</dt><dd>2º A Informática</dd>', html, nome)
            self.assertNotIn('3º B', html, nome)
            self.assertIn('@bottom-left { background: url(', html, nome)   # ondas no rodapé de todas as páginas

    def test_valores_invalidos_e_turma_de_outro_professor_sao_ignorados(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        alheia = Turma.objects.create(nome='Turma alheia', professor=outro)
        html = self.client.get(reverse('apostila_disciplina', args=[self.disc.uuid]),
                               {'estilo': 'xyz', 'turma': str(alheia.uuid), 'instituicao': 'nada'}).content.decode()
        self.assertIn('estilo-gradiente', html)
        self.assertNotIn('Turma alheia', html)
        self.assertNotIn('capa-instituicao', html)

    def test_outro_professor_nao_abre_a_central(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.login(username='outro', password='x')
        r = self.client.get(reverse('central_impressao', args=[self.disc.uuid]))
        self.assertIn(r.status_code, (403, 404))

    def test_zip_offline_usa_estilo_padrao_e_icone_embutido(self):
        import io
        import zipfile
        from .exportacao import gerar_zip_disciplina
        dados, _ = gerar_zip_disciplina(self.disc, baixar_pdfs=False)
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            nome = next(n for n in z.namelist() if n.endswith('apostila.html'))
            html = z.read(nome).decode()
        self.assertIn('estilo-gradiente', html)
        self.assertIn('class="capa-icone"', html)
        self.assertIn('body.estilo-ondas', html)     # CSS do padrão visual embutido
        self.assertNotIn('icones-disciplinas.svg', html)



class RecursosDaAulaTest(TestCase):
    """Telas de vídeos, PDFs e links: passo a passo, rótulos e "+ Adicionar" que cria (não edita) o recurso."""

    def setUp(self):
        from .models import Video
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.aula = Aula.objects.create(disciplina=self.disc, titulo='Camadas', conteudo='Texto', ordem=1)
        self.outra = Aula.objects.create(disciplina=self.disc, titulo='Endereçamento', conteudo='Texto', ordem=2)
        self.video = Video.objects.create(aula=self.aula, titulo='Parte 1', url='https://youtu.be/dQw4w9WgXcQ')
        self.client.force_login(self.prof)

    def test_telas_tem_o_passo_a_passo(self):
        for nome, texto, rotulo in (('gerenciar_videos', 'Como inserir um vídeo', 'Link do vídeo'),
                                    ('gerenciar_pdfs', 'Como inserir um PDF', 'Link do PDF'),
                                    ('gerenciar_links', 'Como inserir um link', 'Link (endereço do site)')):
            r = self.client.get(reverse(nome, args=[self.aula.uuid]))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, texto)
            self.assertContains(r, f'>{rotulo}:</label>')
            self.assertContains(r, '<template id="ra-vazio">')
            self.assertContains(r, '__prefix__')   # bloco vazio para o "+ Adicionar"
            self.assertContains(r, 'recursos-aula.js')
            # Passo a passo aberto só quando a aula ainda não tem esse tipo de recurso (ela já tem 1 vídeo)
            self.assertContains(r, '<details class="ra-ajuda">' if nome == 'gerenciar_videos' else '<details class="ra-ajuda" open>')

    def test_bloco_novo_cria_outro_video(self):
        dados = {'videos-TOTAL_FORMS': '2', 'videos-INITIAL_FORMS': '1', 'videos-MIN_NUM_FORMS': '0', 'videos-MAX_NUM_FORMS': '1000',
                 'videos-0-id': str(self.video.pk), 'videos-0-titulo': 'Parte 1', 'videos-0-url': 'https://youtu.be/dQw4w9WgXcQ',
                 'videos-1-id': '', 'videos-1-titulo': 'Parte 2', 'videos-1-url': 'https://www.youtube.com/watch?v=9bZkp7q19f0'}
        r = self.client.post(reverse('gerenciar_videos', args=[self.aula.uuid]), dados)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(sorted(self.aula.videos.values_list('titulo', flat=True)), ['Parte 1', 'Parte 2'])

    def test_link_repetido_em_todas_as_aulas(self):
        dados = {'links_uteis-TOTAL_FORMS': '1', 'links_uteis-INITIAL_FORMS': '0', 'links_uteis-MIN_NUM_FORMS': '0',
                 'links_uteis-MAX_NUM_FORMS': '1000', 'links_uteis-0-titulo': 'Biblioteca', 'links_uteis-0-url': 'https://exemplo.org/',
                 'repetir_todas_aulas_0': 'on'}
        self.client.post(reverse('gerenciar_links', args=[self.aula.uuid]), dados)
        self.assertEqual(self.outra.links_uteis.get().url, 'https://exemplo.org/')

    def test_menu_explica_e_usa_os_botoes_do_sistema(self):
        r = self.client.get(reverse('menu_recursos', args=[self.aula.uuid]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'específicos de cada aula')
        self.assertContains(r, '1 vídeo nesta aula')
        self.assertContains(r, 'Nenhum PDF ainda')
        for nome in ('gerenciar_videos', 'gerenciar_pdfs', 'gerenciar_links'):
            self.assertContains(r, f'href="{reverse(nome, args=[self.aula.uuid])}" class="btn btn-primary"')
        self.assertNotContains(r, 'class="btn-primary"')


class MinhasTurmasAlunoTest(TestCase):
    """"Minhas turmas": só para o aluno, com as turmas dele e as disciplinas de cada uma."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from academico.models import Aluno, Turma
        User = get_user_model()
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR', first_name='Rita')
        self.ana = User.objects.create_user('ana', password='x', tipo_usuario='ALUNO')
        redes = Disciplina.objects.create(nome='Redes', professor=self.prof)
        algo = Disciplina.objects.create(nome='Algoritmos', professor=self.prof)
        outra = Disciplina.objects.create(nome='Química', professor=self.prof)
        self.t1 = Turma.objects.create(nome='2º A', professor=self.prof)
        self.t1.disciplinas.add(redes, algo)
        vazia = Turma.objects.create(nome='Reforço', professor=self.prof)
        alheia = Turma.objects.create(nome='3º B', professor=self.prof)
        alheia.disciplinas.add(outra)
        aluno = Aluno.objects.create(user=self.ana)
        aluno.turmas.add(self.t1, vazia)
        self.url = reverse('listar_turmas_aluno')

    def test_lista_turmas_e_disciplinas_do_aluno(self):
        self.client.login(username='ana', password='x')
        r = self.client.get(self.url)
        self.assertContains(r, '2º A')
        self.assertContains(r, 'Redes')
        self.assertContains(r, 'Algoritmos')
        self.assertContains(r, 'Reforço')
        self.assertContains(r, 'Nenhuma disciplina foi disponibilizada')
        self.assertContains(r, 'Rita')
        self.assertNotContains(r, '3º B')
        self.assertNotContains(r, 'Química')
        self.assertContains(r, f'href="{self.url}"')          # item no menu do aluno

    def test_professor_nao_tem_a_tela_nem_o_menu(self):
        self.client.login(username='prof', password='x')
        self.assertNotEqual(self.client.get(self.url).status_code, 200)
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.assertNotContains(self.client.get('/'), f'href="{self.url}"')     # início do professor: sem o item


class NavegacaoAulaCelularTest(TestCase):
    """Anterior/próxima (topo, só no smartphone) e "Voltar ao topo" na visualização da aula."""

    def setUp(self):
        from academico.models import Aluno
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.a1 = Aula.objects.create(disciplina=self.disc, titulo='Apresentação', conteudo='x', ordem=1, publicado=True)
        self.a2 = Aula.objects.create(disciplina=self.disc, titulo='Rascunho', conteudo='x', ordem=2, publicado=False)
        self.a3 = Aula.objects.create(disciplina=self.disc, titulo='Camadas', conteudo='x', ordem=3, publicado=True)
        turma = Turma.objects.create(nome='2º A', professor=self.prof)
        turma.disciplinas.add(self.disc)
        self.ana = User.objects.create_user('ana', password='x', tipo_usuario='ALUNO')
        Aluno.objects.create(user=self.ana).turmas.add(turma)

    def ver(self, aula):
        return self.client.get(reverse('visualizar_aula', args=[aula.uuid]))

    def url(self, aula):
        return reverse('visualizar_aula', args=[aula.uuid])

    def test_autor_navega_por_todas_inclusive_rascunho(self):
        self.client.force_login(self.prof)
        r = self.ver(self.a2)
        self.assertContains(r, 'nav-aulas-topo')
        self.assertContains(r, f'href="{self.url(self.a1)}" class="btn btn-outline-primary"')
        self.assertContains(r, f'href="{self.url(self.a3)}" class="btn btn-primary"')
        self.assertContains(r, 'Voltar ao topo')

    def test_aluno_pula_o_rascunho_e_ve_os_limites(self):
        self.client.force_login(self.ana)
        r = self.ver(self.a1)
        self.assertContains(r, f'href="{self.url(self.a3)}" class="btn btn-primary"')
        self.assertContains(r, 'btn btn-outline-primary disabled')       # primeira: sem anterior
        self.assertNotContains(r, self.url(self.a2) + '" class="btn')
        r = self.ver(self.a3)
        self.assertContains(r, f'href="{self.url(self.a1)}" class="btn btn-outline-primary"')
        self.assertContains(r, 'btn btn-primary disabled')               # última: sem próxima

    def test_voltar_ao_topo_vem_antes_dos_recursos(self):
        self.client.force_login(self.prof)
        html = self.ver(self.a3).content.decode()
        self.assertLess(html.index('data-voltar-topo'), html.index('class="sidebar-recursos"'))
        self.assertLess(html.index('class="markdown-body"'), html.index('data-voltar-topo'))


class DisciplinaConcluidaTest(TestCase):
    """Concluir/reabrir com a senha do professor; disciplina concluída trava a edição e protege a exclusão."""

    def setUp(self):
        from acesso import services as acesso
        self.prof = User.objects.create_user('prof', password='segredo123', tipo_usuario='PROFESSOR')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.aula = Aula.objects.create(disciplina=self.disc, titulo='Camadas', conteudo='![x](/media/a.png)', ordem=1)
        self.client.force_login(self.prof)

    def _concluir(self):
        self.disc.concluida = True
        self.disc.save()

    def test_concluir_exige_senha_correta(self):
        url = reverse('concluir_disciplina', args=[self.disc.uuid])
        r = self.client.post(url, {'senha': 'errada'})
        self.assertContains(r, 'Senha incorreta')
        self.disc.refresh_from_db()
        self.assertFalse(self.disc.concluida)
        r = self.client.post(url, {'senha': 'segredo123'})
        self.assertRedirects(r, reverse('detalhes_disciplina', args=[self.disc.uuid]), fetch_redirect_response=False)
        self.disc.refresh_from_db()
        self.assertTrue(self.disc.concluida)
        self.assertIsNotNone(self.disc.data_conclusao)

    def test_reabrir_exige_senha_correta(self):
        self._concluir()
        url = reverse('reabrir_disciplina', args=[self.disc.uuid])
        self.client.post(url, {'senha': ''})
        self.disc.refresh_from_db()
        self.assertTrue(self.disc.concluida)
        self.client.post(url, {'senha': 'segredo123'})
        self.disc.refresh_from_db()
        self.assertFalse(self.disc.concluida)
        self.assertIsNone(self.disc.data_conclusao)

    def test_concluida_bloqueia_edicao_e_mantem_visualizacao(self):
        self._concluir()
        detalhes = reverse('detalhes_disciplina', args=[self.disc.uuid])
        for url in [reverse('editar_disciplina', args=[self.disc.uuid]), reverse('editar_aula', args=[self.aula.uuid]),
                    reverse('criar_aula', args=[self.disc.uuid])]:
            self.assertRedirects(self.client.get(url), detalhes, fetch_redirect_response=False)
        r = self.client.post(reverse('editar_aula', args=[self.aula.uuid]), {'titulo': 'Mudou', 'conteudo': 'x'})
        self.assertRedirects(r, detalhes, fetch_redirect_response=False)
        self.client.post(reverse('alternar_publicacao', args=[self.aula.uuid]))
        self.aula.refresh_from_db()
        self.assertEqual(self.aula.titulo, 'Camadas')
        self.assertFalse(self.aula.publicado)
        r = self.client.post(reverse('reordenar_aulas', args=[self.disc.uuid]), data='{"ordem": []}',
                             content_type='application/json', HTTP_X_CSRFTOKEN='x')
        self.assertEqual(r.status_code, 423)
        # Visualizar, detalhes e exportar continuam liberados
        self.assertEqual(self.client.get(detalhes).status_code, 200)
        self.assertEqual(self.client.get(reverse('visualizar_aula', args=[self.aula.uuid])).status_code, 200)
        self.assertEqual(self.client.get(reverse('exportar_disciplina_zip', args=[self.disc.uuid])).status_code, 200)
        self.assertContains(self.client.get(detalhes), 'Disciplina concluída')
        self.assertContains(self.client.get(reverse('listar_disciplinas')), 'Concluída')

    def test_exclusao_de_concluida_exige_codigo_ciencia_e_senha(self):
        self._concluir()
        url = reverse('excluir_disciplina', args=[self.disc.uuid])
        r = self.client.get(url)
        self.assertContains(r, 'Aulas (capítulos)')
        self.assertContains(r, 'Imagens usadas nos textos das aulas')
        r = self.client.post(url, {'senha': 'segredo123'})
        self.assertContains(r, 'Digite o código')
        self.assertTrue(Disciplina.objects.filter(pk=self.disc.pk).exists())
        r = self.client.post(url, {'senha': 'segredo123', 'confirmar_codigo': self.disc.codigo, 'ciente': '1'})
        self.assertEqual(r['Content-Type'], 'application/zip')
        self.assertFalse(Disciplina.objects.filter(pk=self.disc.pk).exists())

    def test_exclusao_de_aberta_so_exige_senha(self):
        url = reverse('excluir_disciplina', args=[self.disc.uuid])
        self.client.post(url, {'senha': 'errada'})
        self.assertTrue(Disciplina.objects.filter(pk=self.disc.pk).exists())
        r = self.client.post(url, {'senha': 'segredo123'})
        self.assertEqual(r['Content-Type'], 'application/zip')
        self.assertFalse(Disciplina.objects.filter(pk=self.disc.pk).exists())

    def test_filtro_da_lista_mostra_so_concluidas(self):
        Disciplina.objects.create(nome='Algoritmos', professor=self.prof)
        self._concluir()
        # Conta os cards (o menu do topo também lista as disciplinas pelo nome)
        todas = self.client.get(reverse('listar_disciplinas'))
        self.assertContains(todas, '<article class="dc-card', count=2)
        so = self.client.get(reverse('listar_disciplinas') + '?filtro=concluidas')
        self.assertContains(so, '<article class="dc-card concluida"', count=1)
        self.assertContains(so, '<article class="dc-card', count=1)
        self.assertContains(so, 'Mostrando 1 disciplina concluída de 2')
