"""Correção em lote e relatório da prova."""
import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from academico.models import Disciplina
from acesso import services as acesso
from acesso.models import LiberacaoProfessor
from questoes.models import Alternativa, Questao

from . import relatorio
from .models import CorrecaoFolha, ItemVersao, Prova, ProvaBackup, VersaoProva

User = get_user_model()


class BaseProva(TestCase):
    """Prova com 2 versões e 3 questões: 2 de múltipla escolha (alternativas embaralhadas) e 1 dissertativa.

    Q1 (original): A errada, B CERTA, C errada, D errada.
    Q2 (original): A CERTA, B errada, C errada.
    V1: Q1 (ordem original), Q2 (ordem original), Q3 dissertativa  -> gabarito B, A
    V2: Q2 (ordem C, A, B) na posição 1, Q1 (ordem D, C, B, A) na posição 2  -> gabarito B, C
    """

    def setUp(self):
        self.prof = User.objects.create_user('prof', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(self.prof, LiberacaoProfessor.MENSAL)
        disc = Disciplina.objects.create(nome='Redes', professor=self.prof)
        self.q1 = Questao.objects.create(disciplina=disc, tipo='MULTIPLA_ESCOLHA', enunciado='<p>Camada do IP?</p>', criador=self.prof)
        self.a1 = [Alternativa.objects.create(questao=self.q1, texto=t, correta=(t == 'Rede')) for t in ('Física', 'Rede', 'Enlace', 'Aplicação')]
        self.q2 = Questao.objects.create(disciplina=disc, tipo='MULTIPLA_ESCOLHA', enunciado='Porta do HTTP?', criador=self.prof)
        self.a2 = [Alternativa.objects.create(questao=self.q2, texto=t, correta=(t == '80')) for t in ('80', '21', '22')]
        self.q3 = Questao.objects.create(disciplina=disc, tipo='DISSERTATIVA', enunciado='Explique o TCP.', criador=self.prof)
        self.prova = Prova.objects.create(titulo='P1 de Redes', criador=self.prof, total_questoes=3)
        self.v1 = VersaoProva.objects.create(prova=self.prova, numero=1)
        self.v2 = VersaoProva.objects.create(prova=self.prova, numero=2)
        ids = lambda alts, ordem: [alts[i].pk for i in ordem]
        ItemVersao.objects.create(versao=self.v1, posicao=1, questao=self.q1, ordem_alternativas=ids(self.a1, [0, 1, 2, 3]), letra_correta='B')
        ItemVersao.objects.create(versao=self.v1, posicao=2, questao=self.q2, ordem_alternativas=ids(self.a2, [0, 1, 2]), letra_correta='A')
        ItemVersao.objects.create(versao=self.v1, posicao=3, questao=self.q3)
        ItemVersao.objects.create(versao=self.v2, posicao=1, questao=self.q2, ordem_alternativas=ids(self.a2, [2, 0, 1]), letra_correta='B')
        ItemVersao.objects.create(versao=self.v2, posicao=2, questao=self.q1, ordem_alternativas=ids(self.a1, [3, 2, 1, 0]), letra_correta='C')
        self.client.force_login(self.prof)

    def salvar(self, folhas, nota_maxima=10, prova=None):
        url = reverse('provas:correcao_lote_salvar', args=[(prova or self.prova).uuid])
        return self.client.post(url, json.dumps({'nota_maxima': nota_maxima, 'folhas': folhas}), content_type='application/json')


class CorrecaoLoteTest(BaseProva):
    def test_tela_abre_com_versoes(self):
        r = self.client.get(reverse('provas:correcao_lote', args=[self.prova.uuid]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, self.v1.codigo)
        self.assertContains(r, 'provas-lote.js')

    def test_salva_varias_folhas_e_recalcula_no_servidor(self):
        r = self.salvar([
            {'codigo': self.v1.codigo, 'aluno': 'Ana', 'marcacoes': ['B', 'A', ''], 'ajustes': 1},
            {'codigo': self.v2.codigo.lower(), 'aluno': 'Beto', 'marcacoes': ['B', 'A']},   # 1 acerto
            {'codigo': self.v1.codigo, 'aluno': 'Caio', 'marcacoes': ['AB', '', '']},       # anulada + branco
        ])
        self.assertEqual(r.status_code, 200)
        j = r.json()
        self.assertTrue(j['ok'])
        self.assertEqual(len(j['salvas']), 3)
        self.assertEqual(j['recusadas'], [])
        ana = CorrecaoFolha.objects.get(aluno='Ana')
        self.assertEqual((ana.acertos, str(ana.nota), ana.ajustes_manuais, ana.professor), (2, '10.00', 1, self.prof))
        beto = CorrecaoFolha.objects.get(aluno='Beto')
        self.assertEqual((beto.versao, beto.acertos, beto.erros, str(beto.nota)), (self.v2, 1, 1, '5.00'))
        caio = CorrecaoFolha.objects.get(aluno='Caio')
        self.assertEqual((caio.anuladas, caio.brancos, str(caio.nota)), (1, 1, '0.00'))

    def test_recusa_versao_de_outra_prova_sem_perder_as_outras(self):
        outra = Prova.objects.create(titulo='Outra', criador=self.prof, total_questoes=1)
        vo = VersaoProva.objects.create(prova=outra, numero=1)
        r = self.salvar([{'codigo': vo.codigo, 'marcacoes': ['A']}, {'codigo': self.v1.codigo, 'marcacoes': ['B', 'A']}])
        j = r.json()
        self.assertEqual([s['indice'] for s in j['salvas']], [1])
        self.assertEqual([s['indice'] for s in j['recusadas']], [0])
        self.assertFalse(CorrecaoFolha.objects.filter(versao=vo).exists())

    def test_dados_invalidos(self):
        url = reverse('provas:correcao_lote_salvar', args=[self.prova.uuid])
        self.assertEqual(self.client.post(url, 'x', content_type='application/json').status_code, 400)
        self.assertEqual(self.salvar([]).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_outro_professor_nao_acessa(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        self.assertEqual(self.client.get(reverse('provas:correcao_lote', args=[self.prova.uuid])).status_code, 404)
        self.assertEqual(self.client.get(reverse('provas:relatorio', args=[self.prova.uuid])).status_code, 404)
        self.assertEqual(self.salvar([{'codigo': self.v1.codigo, 'marcacoes': ['B']}]).status_code, 404)
        self.assertFalse(CorrecaoFolha.objects.exists())

    def test_aluno_nao_acessa(self):
        aluno = User.objects.create_user('aluno', password='x', tipo_usuario='ALUNO')
        self.client.force_login(aluno)
        r = self.client.get(reverse('provas:correcao_lote', args=[self.prova.uuid]))
        self.assertEqual(r.status_code, 302)


class RelatorioTest(BaseProva):
    def test_relatorio_vazio(self):
        r = self.client.get(reverse('provas:relatorio', args=[self.prova.uuid]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Nenhuma folha corrigida ainda')

    def test_soma_as_versoes_pela_questao_original(self):
        self.salvar([
            {'codigo': self.v1.codigo, 'aluno': 'Ana', 'marcacoes': ['B', 'A', '']},   # Q1 B (certa), Q2 A (certa)
            {'codigo': self.v1.codigo, 'aluno': 'Beto', 'marcacoes': ['C', 'B', '']},  # Q1 C, Q2 B
            # V2: pos1 = Q2 em C,A,B -> marcou A = original "80"(A, certa); pos2 = Q1 em D,C,B,A -> marcou A = original D
            {'codigo': self.v2.codigo, 'aluno': 'Caio', 'marcacoes': ['B', 'A']},
            {'codigo': self.v2.codigo, 'aluno': 'Dani', 'marcacoes': ['', 'AB']},      # branco e anulada
        ])
        dados = relatorio.analisar(self.prova)
        self.assertEqual(dados['resumo']['folhas'], 4)
        q1, q2 = dados['questoes']   # dissertativa fica de fora
        self.assertEqual((q1['correta'], q2['correta']), ('B', 'A'))
        self.assertEqual(q1['enunciado'], 'Camada do IP?')
        self.assertEqual(sorted(q1['posicoes']), [(1, 1), (2, 2)])
        dist1 = {d['letra']: d['n'] for d in q1['distribuicao']}
        self.assertEqual(dist1, {'A': 0, 'B': 1, 'C': 1, 'D': 1})
        self.assertEqual((q1['n'], q1['acertos'], q1['anuladas'], str(q1['p'])), (4, 1, 1, '25.0'))
        dist2 = {d['letra']: d['n'] for d in q2['distribuicao']}
        self.assertEqual(dist2, {'A': 2, 'B': 1, 'C': 0})
        self.assertEqual((q2['acertos'], q2['brancos']), (2, 1))

    def test_alerta_de_distrator_mais_marcado(self):
        folhas = [{'codigo': self.v1.codigo, 'aluno': f'A{i}', 'marcacoes': ['C', 'A', '']} for i in range(5)]
        folhas.append({'codigo': self.v1.codigo, 'aluno': 'Z', 'marcacoes': ['B', 'A', '']})
        self.salvar(folhas)
        q1 = relatorio.analisar(self.prova)['questoes'][0]
        textos = ' '.join(t for _, t in q1['alertas'])
        self.assertIn('Mais alunos marcaram C', textos)
        self.assertIn('Muito difícil', textos)

    def test_discriminacao_com_turma_grande(self):
        # 6 alunos bons (acertam tudo) e 6 fracos (erram tudo) -> D = 1 nas duas
        folhas = [{'codigo': self.v1.codigo, 'aluno': f'B{i}', 'marcacoes': ['B', 'A', '']} for i in range(6)]
        folhas += [{'codigo': self.v1.codigo, 'aluno': f'F{i}', 'marcacoes': ['C', 'C', '']} for i in range(6)]
        self.salvar(folhas)
        dados = relatorio.analisar(self.prova)
        self.assertTrue(dados['tem_discriminacao'])
        self.assertEqual([str(q['d']) for q in dados['questoes']], ['1.00', '1.00'])
        self.assertEqual(str(dados['resumo']['media']), '5.00')

    def test_pagina_e_csv(self):
        self.salvar([{'codigo': self.v1.codigo, 'aluno': 'Ána', 'matricula': '42', 'marcacoes': ['B', 'C', '']}])
        url = reverse('provas:relatorio', args=[self.prova.uuid])
        r = self.client.get(url)
        self.assertContains(r, 'Análise das questões')
        self.assertContains(r, 'Ána')
        csv_alunos = self.client.get(url + '?formato=csv&tipo=alunos')
        self.assertEqual(csv_alunos['Content-Type'], 'text/csv; charset=utf-8')
        texto = csv_alunos.content.decode('utf-8')
        self.assertTrue(texto.startswith('﻿'))
        self.assertIn(f'Ána;42;{self.v1.codigo};1;1;0;0;5,00;10,00;50,0;', texto)
        csv_q = self.client.get(url + '?formato=csv&tipo=questoes').content.decode('utf-8')
        linhas = csv_q.strip().splitlines()
        self.assertEqual(len(linhas), 3)
        self.assertIn('Camada do IP?', linhas[1])


class CorrecoesSalvasTest(BaseProva):
    """Lista geral: folhas do celular e do lote, de todas as provas do professor."""

    def setUp(self):
        super().setUp()
        self.salvar([{'codigo': self.v1.codigo, 'aluno': 'Ana Lote', 'matricula': '777', 'marcacoes': ['B', 'A', '']}])
        url = reverse('provas:leitor_salvar', args=[self.v2.codigo])
        for _ in range(2):   # mesma folha salva duas vezes (toque duplo)
            self.client.post(url, json.dumps({'aluno': 'Beto Celular', 'marcacoes': ['B', 'C']}), content_type='application/json')
        self.url = reverse('provas:todas_correcoes')

    def test_origem_gravada(self):
        self.assertEqual(CorrecaoFolha.objects.get(aluno='Ana Lote').origem, 'lote')
        self.assertEqual(set(CorrecaoFolha.objects.filter(aluno='Beto Celular').values_list('origem', flat=True)), {'celular'})

    def test_lista_tudo_e_marca_repetidas(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Ana Lote')
        self.assertContains(r, 'Beto Celular')
        self.assertContains(r, '2 pelo celular')
        self.assertContains(r, '1 em lote')
        self.assertContains(r, 'possível repetida', count=2)
        self.assertContains(r, f'href="{self.url}"')   # item no menu

    def test_filtros(self):
        r = self.client.get(self.url, {'origem': 'lote'})
        self.assertContains(r, 'Ana Lote')
        self.assertNotContains(r, 'Beto Celular')
        r = self.client.get(self.url, {'q': '777'})
        self.assertContains(r, 'Ana Lote')
        self.assertNotContains(r, 'Beto Celular')
        outra = Prova.objects.create(titulo='Outra', criador=self.prof, total_questoes=1)
        r = self.client.get(self.url, {'prova': str(outra.uuid)})
        self.assertContains(r, 'Nenhuma correção com esses filtros')
        self.assertEqual(self.client.get(self.url, {'prova': 'lixo', 'origem': 'x'}).status_code, 200)

    def test_csv(self):
        r = self.client.get(self.url, {'formato': 'csv', 'origem': 'celular'})
        texto = r.content.decode('utf-8')
        self.assertTrue(texto.startswith('﻿'))
        self.assertEqual(texto.count('Beto Celular'), 2)
        self.assertNotIn('Ana Lote', texto)
        self.assertIn(';Celular;', texto)

    def test_excluir_volta_para_a_lista(self):
        f = CorrecaoFolha.objects.filter(aluno='Beto Celular').first()
        r = self.client.post(reverse('provas:excluir_correcao', args=[self.prova.uuid, f.pk]), {'next': self.url + '?origem=celular'})
        self.assertRedirects(r, self.url + '?origem=celular')
        r = self.client.post(reverse('provas:excluir_correcao', args=[self.prova.uuid, CorrecaoFolha.objects.first().pk]),
                             {'next': 'https://site-externo.com/'})
        self.assertRedirects(r, reverse('provas:correcoes', args=[self.prova.uuid]))

    def test_outro_professor_nao_ve(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        r = self.client.get(self.url)
        self.assertNotContains(r, 'Ana Lote')
        self.assertContains(r, 'Nenhuma folha corrigida ainda')


class ExclusaoEBackupTest(BaseProva):
    """Excluir prova pede a senha, gera backup (arquivo) e a prova volta pela importação."""

    def setUp(self):
        super().setUp()
        self.prof.set_password('senha-certa')
        self.prof.save()
        self.client.force_login(self.prof)
        self.prova.disciplinas.add(self.q1.disciplina)
        self.prova.questoes.add(self.q1, self.q2, self.q3)
        self.salvar([{'codigo': self.v1.codigo, 'aluno': 'Ana', 'marcacoes': ['B', 'A', '']},
                     {'codigo': self.v2.codigo, 'aluno': 'Beto', 'marcacoes': ['B', 'A']}])
        self.url = reverse('provas:excluir', args=[self.prova.uuid])

    def excluir(self, senha='senha-certa'):
        return self.client.post(self.url, {'senha': senha})

    def test_lista_tem_botoes(self):
        r = self.client.get(reverse('provas:listar'))
        self.assertContains(r, f'href="{self.url}"')
        self.assertContains(r, f'href="{reverse("provas:backups")}"')

    def test_get_so_mostra_a_confirmacao(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'senha da sua conta')
        self.assertContains(r, '2 folhas corrigidas')
        self.assertTrue(Prova.objects.filter(pk=self.prova.pk).exists())

    def test_senha_errada_nao_exclui(self):
        r = self.excluir('errada')
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, 'Senha incorreta', status_code=400)
        self.assertTrue(Prova.objects.filter(pk=self.prova.pk).exists())
        self.assertFalse(ProvaBackup.objects.exists())

    def test_bloqueia_depois_de_muitas_senhas_erradas(self):
        for _ in range(5):
            self.excluir('errada')
        r = self.excluir()   # até a senha certa fica bloqueada por um tempo
        self.assertContains(r, 'Muitas senhas erradas')
        self.assertTrue(Prova.objects.filter(pk=self.prova.pk).exists())

    def test_exclui_gera_backup_e_baixa_o_arquivo(self):
        r = self.excluir()
        self.assertRedirects(r, reverse('provas:listar'), fetch_redirect_response=False)
        self.assertFalse(Prova.objects.filter(pk=self.prova.pk).exists())
        self.assertFalse(CorrecaoFolha.objects.exists())
        copia = ProvaBackup.objects.get()
        self.assertEqual((copia.codigo, copia.professor), (self.prova.codigo, self.prof))
        lista = self.client.get(reverse('provas:listar'))
        url_baixar = reverse('provas:baixar_backup', args=[copia.pk])
        self.assertContains(lista, f'<iframe src="{url_baixar}" hidden')
        self.assertNotContains(self.client.get(reverse('provas:listar')), '<iframe')   # só uma vez
        arquivo = self.client.get(url_baixar)
        self.assertIn(f'backup-prova-{self.prova.codigo}-', arquivo['Content-Disposition'])
        dados = json.loads(arquivo.content)
        self.assertEqual(dados['formato'], 'docente-web/prova')
        self.assertEqual(len(dados['versoes']), 2)
        self.assertEqual(dados['versoes'][0]['itens'][0]['questao']['enunciado'], 'Camada do IP?')

    def test_restaura_o_backup_guardado_com_os_mesmos_codigos(self):
        codigo, uuid, codigos_versoes = self.prova.codigo, self.prova.uuid, [self.v1.codigo, self.v2.codigo]
        gabarito_antes = [i['letra'] for i in correcao_gabarito(self.v2)]
        self.excluir()
        copia = ProvaBackup.objects.get()
        r = self.client.post(reverse('provas:restaurar_backup', args=[copia.pk]))
        self.assertRedirects(r, reverse('provas:listar'))
        prova = Prova.objects.get(codigo=codigo)
        self.assertEqual(prova.uuid, uuid)
        self.assertEqual(list(prova.versoes.values_list('codigo', flat=True)), codigos_versoes)
        self.assertEqual(list(prova.disciplinas.all()), [self.q1.disciplina])
        self.assertEqual(prova.questoes.count(), 3)
        v2 = prova.versoes.get(numero=2)
        self.assertEqual([i['letra'] for i in correcao_gabarito(v2)], gabarito_antes)
        self.assertEqual(sorted(CorrecaoFolha.objects.filter(versao__prova=prova).values_list('aluno', flat=True)), ['Ana', 'Beto'])
        copia.refresh_from_db()
        self.assertIsNotNone(copia.restaurado_em)
        # Restaurar de novo: os códigos já estão em uso -> outra cópia com código novo e aviso
        r = self.client.post(reverse('provas:restaurar_backup', args=[copia.pk]), follow=True)
        self.assertContains(r, 'já está em uso')
        self.assertEqual(Prova.objects.filter(titulo='P1 de Redes').count(), 2)

    def test_importa_pelo_arquivo(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.excluir()
        conteudo = self.client.get(reverse('provas:baixar_backup', args=[ProvaBackup.objects.get().pk])).content
        self.q1.delete()   # questão apagada do banco depois da exclusão
        r = self.client.post(reverse('provas:backups'), {'arquivo': SimpleUploadedFile('b.json', conteudo, 'application/json')}, follow=True)
        self.assertContains(r, 'importada')
        self.assertContains(r, 'não existem mais no seu banco')
        prova = Prova.objects.get(titulo='P1 de Redes')
        item = prova.versoes.get(numero=1).itens.get(posicao=1)
        self.assertIsNone(item.questao)
        self.assertEqual(item.letra_correta, 'B')   # o gabarito continua valendo

    def test_arquivo_invalido(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        for conteudo in (b'nao e json', b'{"formato": "outra-coisa"}', b'{"formato": "docente-web/prova", "versao": 1}'):
            r = self.client.post(reverse('provas:backups'), {'arquivo': SimpleUploadedFile('x.json', conteudo)}, follow=True)
            self.assertContains(r, 'backup')
        self.assertEqual(Prova.objects.count(), 1)

    def test_outro_professor_nao_baixa_nem_restaura_e_nao_liga_questoes_alheias(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.excluir()
        copia = ProvaBackup.objects.get()
        conteudo = self.client.get(reverse('provas:baixar_backup', args=[copia.pk])).content
        self.client.get(reverse('provas:listar'))   # exibe (e consome) o aviso "Prova excluída"
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        self.assertEqual(self.client.get(reverse('provas:baixar_backup', args=[copia.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('provas:restaurar_backup', args=[copia.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('provas:backups')), copia.codigo)
        # Importando o arquivo do colega: a prova é criada para ele, sem as questões e disciplinas do colega
        self.client.post(reverse('provas:backups'), {'arquivo': SimpleUploadedFile('b.json', conteudo)})
        prova = Prova.objects.get(criador=outro)
        self.assertEqual(prova.disciplinas.count(), 0)
        self.assertEqual(prova.questoes.count(), 0)
        self.assertFalse(ItemVersao.objects.filter(versao__prova=prova, questao__isnull=False).exists())
        self.assertTrue(all(f.professor == outro for f in CorrecaoFolha.objects.filter(versao__prova=prova)))


def correcao_gabarito(versao):
    from .correcao import gabarito_versao
    return gabarito_versao(versao)


class GabaritoAoAlunoTest(BaseProva):
    """O professor marca quando o aluno pode consultar o gabarito; o link/QR Code sai no rodapé das questões."""

    def setUp(self):
        super().setUp()
        self.url = reverse('provas:liberar_gabarito', args=[self.prova.uuid])
        self.consulta = reverse('provas:consulta_gabarito', args=[self.v2.codigo])

    def ver_como_aluno(self, codigo=None):
        self.client.logout()
        return self.client.get(reverse('provas:consulta_gabarito', args=[codigo or self.v2.codigo]))

    def test_lista_tem_o_botao(self):
        self.assertContains(self.client.get(reverse('provas:listar')), f'href="{self.url}"')

    def test_fechado_por_padrao(self):
        r = self.ver_como_aluno()
        self.assertContains(r, 'ainda não foi liberado')
        self.assertNotContains(r, 'Porta do HTTP?')

    def test_liberar_agora(self):
        self.assertRedirects(self.client.post(self.url, {'acao': 'agora'}), self.url)
        self.prova.refresh_from_db()
        self.assertTrue(self.prova.gabarito_liberado)
        r = self.ver_como_aluno()
        self.assertContains(r, 'Porta do HTTP?')
        # V2: posição 1 = Q2 com a ordem C, A, B → o "80" é a letra B
        self.assertContains(r, '<li class="correta"><span class="letra">B)</span>')
        self.assertContains(r, '<li><span>1</span><b>B</b></li>', html=False)

    def test_agendar_e_fechar(self):
        import datetime
        from django.utils import timezone
        amanha = timezone.localtime() + datetime.timedelta(days=1)
        self.client.post(self.url, {'acao': 'agendar', 'abertura': amanha.strftime('%Y-%m-%dT%H:%M')})
        self.prova.refresh_from_db()
        self.assertIsNotNone(self.prova.gabarito_liberado_em)
        self.assertFalse(self.prova.gabarito_liberado)
        r = self.ver_como_aluno()
        self.assertContains(r, 'Ele abre em')
        self.assertContains(r, amanha.strftime('%d/%m/%Y'))
        self.client.force_login(self.prof)
        ontem = timezone.localtime() - datetime.timedelta(days=1)
        self.client.post(self.url, {'acao': 'agendar', 'abertura': ontem.strftime('%Y-%m-%dT%H:%M')})
        self.prova.refresh_from_db()
        self.assertTrue(self.prova.gabarito_liberado)
        self.client.post(self.url, {'acao': 'fechar'})
        self.prova.refresh_from_db()
        self.assertIsNone(self.prova.gabarito_liberado_em)

    def test_data_invalida(self):
        r = self.client.post(self.url, {'acao': 'agendar', 'abertura': 'amanhã'})
        self.assertContains(r, 'Informe a data e a hora', status_code=400)

    def test_professor_ve_previa_antes_de_liberar(self):
        r = self.client.get(self.consulta)
        self.assertContains(r, 'Prévia do professor')
        self.assertContains(r, 'Porta do HTTP?')

    def test_outro_professor_nao_configura(self):
        outro = User.objects.create_user('outro', password='x', tipo_usuario='PROFESSOR')
        acesso.liberar(outro, LiberacaoProfessor.MENSAL)
        self.client.force_login(outro)
        self.assertEqual(self.client.post(self.url, {'acao': 'agora'}).status_code, 404)
        r = self.client.get(self.consulta)              # e não ganha prévia
        self.assertContains(r, 'ainda não foi liberado')

    def test_codigo_inexistente(self):
        self.assertEqual(self.ver_como_aluno('XYZ-99').status_code, 404)

    def test_rodape_com_qr_nas_questoes_e_nao_na_folha(self):
        r = self.client.get(reverse('provas:imprimir', args=[self.v1.uuid]))
        html = r.content.decode()
        self.assertEqual(html.count('class="rodape-consulta"'), 1)
        self.assertIn('<tfoot>', html)
        self.assertIn(f'http://testserver{reverse("provas:consulta_gabarito", args=[self.v1.codigo])}', html)
        # O rodapé fica depois da Folha de Resposta (que vem antes, sem ele)
        self.assertLess(html.index('class="folha fr"'), html.index('class="pagina-q"'))
        self.assertNotIn('rodape-consulta', html[html.index('class="folha fr"'):html.index('class="folha rosto"')])
        # Versão do professor (com respostas) não leva o QR do aluno
        r = self.client.get(reverse('provas:imprimir', args=[self.v1.uuid]) + '?gabarito=1')
        self.assertNotContains(r, 'class="rodape-consulta"')
        # Todas as versões: um rodapé por versão, cada um com o seu código
        r = self.client.get(reverse('provas:imprimir_todas', args=[self.prova.uuid]))
        self.assertContains(r, 'class="rodape-consulta"', count=2)
        self.assertContains(r, reverse('provas:consulta_gabarito', args=[self.v2.codigo]))
