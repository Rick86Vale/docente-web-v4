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

