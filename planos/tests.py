# Path: planos/tests.py
"""Planos de Aula: assistente (local, prompt, resposta da IA), período, calendário/feriado, execução,
biblioteca, exportação (PDF/Word), link compartilhado, BNCC e isolamento entre professores."""
import datetime
import io
import json
import zipfile
from xml.dom import minidom

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from acesso import services as acesso
from acesso.models import LiberacaoProfessor
from academico.models import Disciplina, Turma

from . import assistente, servicos
from .models import DiaSemAula, EtapaPlano, HabilidadeBNCC, HorarioAula, PlanoAula, RecursoPlano

SEG = datetime.date(2027, 3, 1)  # uma segunda-feira


class Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR', first_name='Rita')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        self.disc = Disciplina.objects.create(nome='Redes de Computadores', professor=self.prof)
        self.turma = Turma.objects.create(nome='2º A', professor=self.prof)
        self.turma.disciplinas.add(self.disc)
        self.turma_b = Turma.objects.create(nome='2º B', professor=self.prof)
        self.turma_b.disciplinas.add(self.disc)
        self.client.force_login(self.prof)

    def plano(self, **extra):
        dados = dict(professor=self.prof, disciplina=self.disc, turma=self.turma, titulo='Modelo OSI', data=SEG)
        dados.update(extra)
        p = PlanoAula.objects.create(**dados)
        EtapaPlano.objects.create(plano=p, ordem=1, tipo='ACOLHIMENTO', titulo='Abertura', minutos=10)
        EtapaPlano.objects.create(plano=p, ordem=2, tipo='PRATICA', titulo='Prática', minutos=40)
        RecursoPlano.objects.create(plano=p, ordem=1, tipo='LINK', titulo='Simulador', url='https://example.com')
        return p

    def horario(self, dia, turma=None, hora=datetime.time(7, 30)):
        return HorarioAula.objects.create(professor=self.prof, turma=turma or self.turma, disciplina=self.disc,
                                          dia_semana=dia, hora_inicio=hora)


class AssistenteTest(Base):
    def test_gerar_local_fecha_a_duracao(self):
        h = HabilidadeBNCC.objects.get(codigo='EM13MAT315', professor=None)
        for met in ('', 'INVERTIDA', 'PROBLEMAS', 'GAMIFICACAO'):
            r = assistente.gerar_local('Algoritmos', 100, met, [h], '1ª série EM')
            self.assertEqual(sum(e['minutos'] for e in r['etapas']), 100, met)
            self.assertTrue(r['objetivos'] and r['atividades'] and r['avaliacao_criterios'])

    def test_ler_resposta_com_cerca_e_validacao(self):
        texto = 'Claro!\n```json\n' + json.dumps({
            'objetivos': ['Entender camadas'],
            'etapas': [{'tipo': 'pratica', 'titulo': 'Lab', 'minutos': '25'}, {'tipo': 'XYZ', 'minutos': 'abc'}],
            'recursos': [{'tipo': 'video', 'titulo': 'Vídeo', 'url': 'javascript:alert(1)'}, 'Apostila']}) + '\n```'
        r = assistente.ler_resposta(texto)
        self.assertEqual([e['tipo'] for e in r['etapas']], ['PRATICA', 'OUTRA'])
        self.assertEqual(r['etapas'][1]['minutos'], 10)
        self.assertEqual(r['recursos'][0]['url'], '')  # só http(s)
        self.assertEqual(r['recursos'][1]['titulo'], 'Apostila')
        for ruim in ('', 'sem json', '{"a": 1', '[1]', '{"slides": ["x"]}'):
            with self.assertRaises(ValueError):
                assistente.ler_resposta(ruim)

    def test_novo_local_cria_plano_com_etapas(self):
        h = HabilidadeBNCC.objects.get(codigo='CG02')
        r = self.client.post(reverse('planos:novo'), {
            'acao': 'local', 'disciplina': self.disc.pk, 'turma': self.turma.pk, 'tema': 'Camadas TCP/IP',
            'duracao_min': 50, 'quantidade_aulas': 2, 'data': '2027-03-01', 'habilidades': [h.pk],
            'metodologia': 'ESTACOES'})
        p = PlanoAula.objects.get(titulo='Camadas TCP/IP')
        self.assertRedirects(r, reverse('planos:editar', args=[p.uuid]))
        self.assertEqual(p.minutos_etapas(), 100)
        self.assertEqual(list(p.habilidades.all()), [h])
        self.assertEqual(p.situacao, 'PLANEJADO')

    def test_novo_prompt_e_importar(self):
        base = {'disciplina': self.disc.pk, 'tema': 'Sub-redes', 'duracao_min': 50, 'quantidade_aulas': 1}
        r = self.client.post(reverse('planos:novo'), dict(base, acao='prompt'))
        self.assertContains(r, 'Responda SOMENTE com um JSON')
        self.assertFalse(PlanoAula.objects.exists())
        r = self.client.post(reverse('planos:novo'), dict(base, acao='importar', resposta_ia='nada aqui'))
        self.assertContains(r, 'Resposta da IA')
        resp = json.dumps({'objetivos': ['Calcular máscaras'], 'etapas': [{'tipo': 'EXPLICACAO', 'titulo': 'CIDR', 'minutos': 50}]})
        self.client.post(reverse('planos:novo'), dict(base, acao='importar', resposta_ia=resp))
        p = PlanoAula.objects.get(titulo='Sub-redes')
        self.assertEqual(p.objetivos, 'Calcular máscaras')
        self.assertEqual(p.etapas.get().titulo, 'CIDR')

    def test_anexo_txt_vira_texto_de_apoio(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        anexo = SimpleUploadedFile('apoio.txt', 'Roteamento estático e dinâmico'.encode())
        r = self.client.post(reverse('planos:novo'), {
            'acao': 'prompt', 'disciplina': self.disc.pk, 'tema': 'Roteamento', 'duracao_min': 50,
            'quantidade_aulas': 1, 'anexo': anexo})
        self.assertContains(r, 'Roteamento estático e dinâmico')

    def test_turma_sem_a_disciplina_e_recusada(self):
        outra = Turma.objects.create(nome='Sem redes', professor=self.prof)
        r = self.client.post(reverse('planos:novo'), {'acao': 'local', 'disciplina': self.disc.pk, 'turma': outra.pk,
                                                      'tema': 'X', 'duracao_min': 50, 'quantidade_aulas': 1})
        self.assertContains(r, 'não tem a disciplina')
        self.assertFalse(PlanoAula.objects.exists())

    def test_refazer_roteiro_sem_substituir(self):
        p = self.plano()
        self.client.post(reverse('planos:assistente', args=[p.uuid]), {'acao': 'local', 'substituir': ['0']})
        self.assertGreater(p.etapas.count(), 2)
        self.client.post(reverse('planos:assistente', args=[p.uuid]), {'acao': 'local', 'substituir': ['0', '1']})
        self.assertFalse(p.etapas.filter(titulo='Abertura').exists())
        r = self.client.get(reverse('planos:prompt', args=[p.uuid]))
        self.assertIn('Modelo OSI', r.json()['prompt'])


class PeriodoCalendarioTest(Base):
    def test_semana_com_horarios(self):
        self.horario(0)
        self.horario(2)
        r = self.client.post(reverse('planos:periodo'), {
            'acao': 'criar', 'tipo': 'SEMANA', 'disciplina': self.disc.pk, 'turma': self.turma.pk,
            'inicio': '2027-03-01', 'tema': 'Endereçamento IP', 'temas': 'IPv4\nIPv6'})
        planos = list(PlanoAula.objects.order_by('data'))
        self.assertEqual([p.data for p in planos], [SEG, SEG + datetime.timedelta(days=2)])
        self.assertEqual([p.titulo for p in planos], ['IPv4', 'IPv6'])
        self.assertEqual(planos[0].horario, datetime.time(7, 30))
        self.assertTrue(all(p.etapas.exists() for p in planos))
        self.assertEqual(r.status_code, 302)

    def test_previa_e_bimestre_sem_turma_com_dias_marcados(self):
        dados = {'tipo': 'BIMESTRE', 'disciplina': self.disc.pk, 'inicio': '2027-03-01', 'fim': '2027-03-14', 'tema': 'Redes'}
        r = self.client.post(reverse('planos:periodo'), dict(dados, acao='criar'))
        self.assertContains(r, 'Sem turma, marque os dias de aula')
        r = self.client.post(reverse('planos:periodo'), dict(dados, acao='previa', dias_semana=['1', '3']))
        self.assertContains(r, 'Prévia: 4 aulas')
        self.assertFalse(PlanoAula.objects.exists())
        DiaSemAula.objects.create(professor=self.prof, data=SEG + datetime.timedelta(days=1), motivo='Feriado')
        self.client.post(reverse('planos:periodo'), dict(dados, acao='criar', dias_semana=['1', '3']))
        self.assertEqual(PlanoAula.objects.count(), 3)  # a terça do feriado fica de fora

    def test_feriado_empurra_as_aulas(self):
        self.horario(0)
        self.horario(2)
        a = self.plano(titulo='A', data=SEG)
        b = self.plano(titulo='B', data=SEG + datetime.timedelta(days=2))
        feito = self.plano(titulo='Feito', data=SEG + datetime.timedelta(days=2), situacao='CONCLUIDO', turma=self.turma_b)
        self.client.post(reverse('planos:configurar'), {'acao': 'folga', 'data': '2027-03-01', 'motivo': 'Carnaval',
                                                        'turma': self.turma.pk, 'empurrar': 'on'})
        a.refresh_from_db(); b.refresh_from_db(); feito.refresh_from_db()
        self.assertEqual(a.data, SEG + datetime.timedelta(days=2))
        self.assertEqual(b.data, SEG + datetime.timedelta(days=7))
        self.assertEqual(feito.data, SEG + datetime.timedelta(days=2))

    def test_feriado_sem_horarios_anda_uma_semana(self):
        p = self.plano(turma=None)
        self.assertEqual(servicos.empurrar(self.prof, SEG), 1)
        p.refresh_from_db()
        self.assertEqual(p.data, SEG + datetime.timedelta(days=7))

    def test_mover_por_arrastar(self):
        p = self.plano()
        r = self.client.post(reverse('planos:mover', args=[p.uuid]), {'data': '2027-03-05'}, HTTP_ACCEPT='application/json')
        self.assertEqual(r.json(), {'ok': True, 'data': '2027-03-05'})
        r = self.client.post(reverse('planos:mover', args=[p.uuid]), {'data': 'ontem'}, HTTP_ACCEPT='application/json')
        self.assertEqual(r.status_code, 400)
        p.refresh_from_db()
        self.assertEqual(p.data, datetime.date(2027, 3, 5))

    def test_calendario_semana_mes_lista(self):
        self.plano()
        DiaSemAula.objects.create(professor=self.prof, data=SEG + datetime.timedelta(days=1), motivo='Conselho de classe')
        for modo in ('semana', 'mes', 'lista'):
            r = self.client.get(reverse('planos:calendario'), {'modo': modo, 'data': '2027-03-01', 'turma': 'x-invalido'})
            self.assertContains(r, 'Modelo OSI', msg_prefix=modo)
            self.assertContains(r, 'Conselho de classe', msg_prefix=modo)
        r = self.client.get(reverse('planos:calendario'), {'data': 'lixo'})
        self.assertEqual(r.status_code, 200)

    def test_horarios_configuracao(self):
        r = self.client.post(reverse('planos:configurar'), {'acao': 'horario', 'turma': self.turma.pk, 'disciplina': self.disc.pk,
                                                            'dia_semana': 3, 'hora_inicio': '09:00', 'aulas': 2, 'duracao_min': 45})
        self.assertRedirects(r, reverse('planos:configurar'))
        h = HorarioAula.objects.get()
        self.assertEqual(str(h), 'Qui 09:00 · 2×45 min')
        self.client.post(reverse('planos:configurar'), {'acao': 'remover_horario', 'id': 'abc'})
        self.client.post(reverse('planos:configurar'), {'acao': 'remover_horario', 'id': h.pk})
        self.assertFalse(HorarioAula.objects.exists())


class ExecucaoBibliotecaTest(Base):
    def test_concluir_etapa_e_aula(self):
        p = self.plano()
        e = p.etapas.first()
        r = self.client.post(reverse('planos:concluir_etapa', args=[p.uuid, e.pk]), {'concluida': '1'}, HTTP_ACCEPT='application/json')
        self.assertEqual(r.json(), {'ok': True, 'concluida': True, 'feitas': 1, 'total': 2})
        self.client.post(reverse('planos:concluir', args=[p.uuid]), {'concluido': '1'})
        p.refresh_from_db()
        self.assertEqual(p.situacao, 'CONCLUIDO')
        self.assertIsNotNone(p.concluido_em)
        self.assertFalse(p.etapas.filter(concluida=False).exists())
        self.client.post(reverse('planos:observacoes', args=[p.uuid]), {'obs_funcionou': 'O simulador', 'obs_duvidas': 'Máscara'})
        p.refresh_from_db()
        self.assertEqual(p.obs_funcionou, 'O simulador')
        self.assertContains(self.client.get(reverse('planos:ver', args=[p.uuid])), 'etapas concluídas: <span data-placar>2 de 2</span>')

    def test_editor_salva_reordena_e_remove(self):
        p = self.plano()
        e1, e2 = p.etapas.all()
        r_ = p.recursos.get()
        dados = {'titulo': 'Modelo OSI revisado', 'disciplina': self.disc.pk, 'turma': self.turma.pk, 'data': '2027-03-01',
                 'duracao_min': 50, 'quantidade_aulas': 1, 'situacao': 'PLANEJADO', 'objetivos': 'Um\nDois',
                 'etapas-TOTAL_FORMS': 3, 'etapas-INITIAL_FORMS': 2, 'etapas-MIN_NUM_FORMS': 0, 'etapas-MAX_NUM_FORMS': 1000,
                 'etapas-0-id': e1.pk, 'etapas-0-ordem': 2, 'etapas-0-tipo': 'ACOLHIMENTO', 'etapas-0-titulo': 'Abertura', 'etapas-0-minutos': 5,
                 'etapas-1-id': e2.pk, 'etapas-1-ordem': 1, 'etapas-1-tipo': 'PRATICA', 'etapas-1-titulo': 'Prática', 'etapas-1-minutos': 40,
                 'etapas-1-DELETE': 'on',
                 'etapas-2-ordem': 3, 'etapas-2-tipo': 'ENCERRAMENTO', 'etapas-2-titulo': 'Síntese', 'etapas-2-minutos': 5,
                 'recursos-TOTAL_FORMS': 1, 'recursos-INITIAL_FORMS': 1, 'recursos-MIN_NUM_FORMS': 0, 'recursos-MAX_NUM_FORMS': 1000,
                 'recursos-0-id': r_.pk, 'recursos-0-ordem': 1, 'recursos-0-tipo': 'VIDEO', 'recursos-0-titulo': 'Vídeo',
                 'recursos-0-url': 'https://example.com/v'}
        r = self.client.post(reverse('planos:editar', args=[p.uuid]), dados)
        self.assertRedirects(r, reverse('planos:editar', args=[p.uuid]))
        p.refresh_from_db()
        self.assertEqual(p.titulo, 'Modelo OSI revisado')
        self.assertEqual([e.titulo for e in p.etapas.all()], ['Abertura', 'Síntese'])
        self.assertEqual(p.recursos.get().tipo, 'VIDEO')
        r = self.client.get(reverse('planos:editar', args=[p.uuid]))
        self.assertContains(r, 'data-formset="etapas"')
        self.assertContains(r, 'etapas-__prefix__-titulo')

    def test_replicar_para_outra_turma_na_proxima_aula(self):
        self.horario(4, turma=self.turma_b)
        p = self.plano(obs_funcionou='segredo', token_link='abc')
        p.habilidades.add(HabilidadeBNCC.objects.get(codigo='CG05'))
        self.client.post(reverse('planos:duplicar', args=[p.uuid]), {'turma': self.turma_b.uuid, 'proxima_aula': '1'})
        c = PlanoAula.objects.exclude(pk=p.pk).get()
        self.assertEqual(c.turma, self.turma_b)
        self.assertEqual(c.data.weekday(), 4)
        self.assertEqual((c.origem, c.obs_funcionou, c.token_link), (p, '', None))
        self.assertEqual(c.etapas.count(), 2)
        self.assertEqual(c.recursos.count(), 1)
        self.assertEqual(c.habilidades.get().codigo, 'CG05')
        r = self.client.post(reverse('planos:duplicar', args=[p.uuid]), {'turma': 'nao-e-uuid'})
        self.assertEqual(r.status_code, 404)

    def test_biblioteca_busca_e_reutiliza_etapa(self):
        p = self.plano()
        outro = self.plano(titulo='Cabeamento', data=None)
        r = self.client.get(reverse('planos:biblioteca'), {'q': 'osi'})
        self.assertContains(r, 'Modelo OSI')
        self.assertNotContains(r, 'Cabeamento</a>')
        r = self.client.get(reverse('planos:biblioteca'), {'aba': 'etapas', 'q': 'prática'})
        self.assertContains(r, 'Prática')
        self.client.get(reverse('planos:biblioteca'), {'aba': 'materiais', 'disciplina': 'zzz'})
        etapa = p.etapas.get(titulo='Prática')
        self.client.post(reverse('planos:reutilizar'), {'destino': outro.uuid, 'etapa': etapa.pk})
        self.assertEqual(outro.etapas.count(), 3)
        r = self.client.post(reverse('planos:reutilizar'), {'destino': outro.uuid, 'etapa': 'x'})
        self.assertEqual(r.status_code, 302)

    def test_como_usar_tem_passo_a_passo_e_base_legal(self):
        r = self.client.get(reverse('planos:ajuda'))
        for texto in ('Passo 1', 'Criação assistida', 'Dúvidas frequentes', 'https://basenacionalcomum.mec.gov.br/',
                      'https://www.planalto.gov.br/ccivil_03/leis/l9394.htm', 'elaborar e cumprir plano de trabalho',
                      'class="ativa"><i class="fas fa-circle-question"'):
            self.assertContains(r, texto)
        self.assertContains(self.client.get(reverse('planos:inicio')), reverse('planos:ajuda'))

    def test_inicio_e_excluir(self):
        p = self.plano()
        r = self.client.get(reverse('planos:inicio'))
        self.assertContains(r, 'Configuração inicial')
        self.assertContains(r, 'Criação assistida')
        self.client.post(reverse('planos:excluir', args=[p.uuid]))
        self.assertFalse(PlanoAula.objects.exists())


class ExportarCompartilharTest(Base):
    def test_word_e_um_docx_valido(self):
        p = self.plano(objetivos='Entender <camadas> & protocolos')
        r = self.client.get(reverse('planos:word', args=[p.uuid]))
        self.assertIn('attachment; filename="plano-modelo-osi.docx"', r['Content-Disposition'])
        z = zipfile.ZipFile(io.BytesIO(r.content))
        self.assertIsNone(z.testzip())
        for nome in z.namelist():
            if nome.endswith('.xml') or nome.endswith('.rels'):
                minidom.parseString(z.read(nome))
        doc = z.read('word/document.xml').decode()
        self.assertIn('Entender &lt;camadas&gt; &amp; protocolos', doc)
        self.assertIn('Abertura', doc)

    def test_impressao(self):
        p = self.plano(obs_ajustes='Mais tempo na prática')
        r = self.client.get(reverse('planos:imprimir', args=[p.uuid]))
        self.assertContains(r, 'window.print()')
        self.assertContains(r, 'Mais tempo na prática')

    def test_link_publico_e_revogavel(self):
        p = self.plano(obs_ajustes='nota interna')
        self.client.post(reverse('planos:compartilhar', args=[p.uuid]), {'acao': 'gerar'})
        p.refresh_from_db()
        url = reverse('planos:publico', args=[p.token_link])
        self.client.logout()
        r = self.client.get(url)
        self.assertContains(r, 'somente leitura')
        self.assertContains(r, 'Modelo OSI')
        self.assertNotContains(r, 'nota interna')
        self.assertContains(r, 'noindex')
        self.client.force_login(self.prof)
        self.client.post(reverse('planos:compartilhar', args=[p.uuid]), {'acao': 'revogar'})
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 404)


class BNCCTest(Base):
    def test_semente_e_busca(self):
        self.assertEqual(HabilidadeBNCC.objects.filter(professor=None, tipo='COMPETENCIA').count(), 10)
        r = self.client.get(reverse('planos:bncc_buscar'), {'q': 'EF06MA01'})
        self.assertEqual([i['codigo'] for i in r.json()['itens']], ['EF06MA01'])
        r = self.client.get(reverse('planos:bncc_buscar'), {'q': 'pensamento científico'})
        self.assertIn('CG02', [i['codigo'] for i in r.json()['itens']])

    def test_personalizar_codigo_do_sistema_e_importar(self):
        sistema = HabilidadeBNCC.objects.get(codigo='CG01', professor=None)
        self.client.post(reverse('planos:bncc'), {'acao': 'salvar', 'codigo': 'cg01', 'tipo': 'COMPETENCIA', 'etapa': '',
                                                  'descricao': 'Minha versão'})
        visiveis = HabilidadeBNCC.visiveis(self.prof).filter(codigo='CG01')
        self.assertEqual([h.descricao for h in visiveis], ['Minha versão'])
        sistema.refresh_from_db()
        self.assertNotEqual(sistema.descricao, 'Minha versão')
        texto = '(EF09MA01) Reconhecer que, uma vez fixada uma unidade...\nEM13LGG101; Compreender processos\nlinha sem código'
        self.client.post(reverse('planos:bncc'), {'acao': 'importar', 'texto': texto})
        meus = dict(HabilidadeBNCC.objects.filter(professor=self.prof).values_list('codigo', 'etapa'))
        self.assertEqual(meus.get('EF09MA01'), 'EF')
        self.assertEqual(meus.get('EM13LGG101'), 'EM')
        self.client.post(reverse('planos:bncc'), {'acao': 'remover', 'id': 'zz'})
        self.assertEqual(self.client.get(reverse('planos:bncc'), {'editar': sistema.pk}).status_code, 200)


class IsolamentoTest(Base):
    def test_outro_professor_nao_ve_nem_altera(self):
        p = self.plano()
        User = get_user_model()
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        HabilidadeBNCC.objects.create(professor=self.prof, codigo='XX01', descricao='Privado')
        self.client.force_login(outro)
        for nome in ('ver', 'editar', 'imprimir', 'word', 'prompt'):
            self.assertEqual(self.client.get(reverse(f'planos:{nome}', args=[p.uuid])).status_code, 404, nome)
        for nome in ('concluir', 'mover', 'duplicar', 'compartilhar', 'excluir'):
            self.assertEqual(self.client.post(reverse(f'planos:{nome}', args=[p.uuid]), {'data': '2027-03-02'}).status_code, 404, nome)
        self.assertNotContains(self.client.get(reverse('planos:calendario'), {'data': '2027-03-01'}), 'Modelo OSI')
        self.assertNotContains(self.client.get(reverse('planos:biblioteca')), 'Modelo OSI')
        self.assertEqual(self.client.get(reverse('planos:bncc_buscar'), {'q': 'XX01'}).json()['itens'], [])
        r = self.client.post(reverse('planos:novo'), {'acao': 'local', 'disciplina': self.disc.pk, 'tema': 'Invasão',
                                                      'duracao_min': 50, 'quantidade_aulas': 1})
        self.assertEqual(r.status_code, 200)
        p.refresh_from_db()
        self.assertEqual((p.data, p.situacao, PlanoAula.objects.count()), (SEG, 'PLANEJADO', 1))

    def test_aluno_e_anonimo_sao_barrados(self):
        aluno = get_user_model().objects.create_user('ana', password='x', tipo_usuario='ALUNO')
        self.client.force_login(aluno)
        self.assertNotEqual(self.client.get(reverse('planos:inicio')).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('planos:inicio')).status_code, 302)
