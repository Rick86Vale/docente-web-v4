# indicadores/armazenamento.py
"""
Gestão de dados do sistema (Administrador): quanto espaço ocupam as imagens e os
dados do banco, por disciplina, por questionário, por professor e por usuário.

Como é medido
- Imagens: tamanho real dos arquivos em MEDIA_ROOT. Cada arquivo é atribuído a quem
  o usa: imagem de questão/alternativa/tutorial pelo campo do modelo; imagem colada
  numa aula (pasta "aulas/") pelo link dela no texto da aula, da questão etc.
  Arquivo que ninguém usa aparece como "sem uso".
- Dados do banco: o tamanho real de cada tabela (SQLite: tabela dbstat, com os
  índices) é repartido entre as linhas na proporção do texto de cada uma
  (+ um custo fixo por linha). A soma por professor bate com o tamanho das tabelas;
  o valor de cada professor é uma estimativa boa, não uma medida byte a byte.
Somente leitura: nada é alterado.
"""
import os
import re
from collections import defaultdict

from django.apps import apps
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.db.models import Count, F, IntegerField, Sum, TextField, Value
from django.db.models.functions import Cast, Coalesce, Length

CHAVE_CACHE = 'indicadores:armazenamento:v1'
CUSTO_LINHA = 64          # bytes "fixos" por linha (chaves, datas, números) no rateio

CATEGORIAS = [
    ('disciplinas', 'Disciplinas e aulas', 'fa-book'),
    ('questoes', 'Banco de questões', 'fa-circle-question'),
    ('questionarios', 'Questionários e respostas', 'fa-clock'),
    ('quiz', 'Quiz ao vivo', 'fa-bolt'),
    ('provas', 'Provas impressas', 'fa-print'),
    ('notas', 'Registro de notas', 'fa-table-list'),
    ('turmas', 'Turmas, avisos e cadastros', 'fa-users'),
    ('tutoriais', 'Tutoriais', 'fa-circle-play'),
]

# (modelo, categoria, caminho até o professor, até a disciplina, até o questionário, até quem gerou a linha)
# "quem gerou": o aluno, quando a linha nasce da resposta/leitura dele; senão o próprio professor.
TABELAS = [
    ('academico.Disciplina', 'disciplinas', 'professor', 'pk', None, None),
    ('academico.Aula', 'disciplinas', 'disciplina__professor', 'disciplina', None, None),
    ('academico.AulaLida', 'disciplinas', 'aula__disciplina__professor', 'aula__disciplina', None, 'aluno__user'),
    ('academico.Video', 'disciplinas', 'aula__disciplina__professor', 'aula__disciplina', None, None),
    ('academico.PDF', 'disciplinas', 'aula__disciplina__professor', 'aula__disciplina', None, None),
    ('academico.LinkUtil', 'disciplinas', 'aula__disciplina__professor', 'aula__disciplina', None, None),
    ('academico.ComentarioContextual', 'disciplinas', 'aula__disciplina__professor', 'aula__disciplina', None, None),
    ('questoes.QuizCapitulo', 'disciplinas', 'aula__disciplina__professor', 'aula__disciplina', None, None),
    ('questoes.TentativaQuiz', 'disciplinas', 'quiz__aula__disciplina__professor', 'quiz__aula__disciplina', None, 'aluno'),
    ('questoes.RespostaQuestaoQuiz', 'disciplinas', 'tentativa__quiz__aula__disciplina__professor',
     'tentativa__quiz__aula__disciplina', None, 'tentativa__aluno'),

    ('questoes.Questao', 'questoes', 'disciplina__professor', 'disciplina', None, None),
    ('questoes.Alternativa', 'questoes', 'questao__disciplina__professor', 'questao__disciplina', None, None),

    ('questoes.Questionario', 'questionarios', 'criador', 'disciplina', 'pk', None),
    ('questoes.QuestaoQuestionario', 'questionarios', 'questionario__criador', 'questionario__disciplina', 'questionario', None),
    ('questoes.ExcecaoAlunoQuestionario', 'questionarios', 'questionario__criador', 'questionario__disciplina', 'questionario', None),
    ('questoes.TentativaQuestionario', 'questionarios', 'questionario__criador', 'questionario__disciplina', 'questionario', 'aluno'),
    ('questoes.RespostaQuestao', 'questionarios', 'tentativa__questionario__criador', 'tentativa__questionario__disciplina',
     'tentativa__questionario', 'tentativa__aluno'),
    ('questoes.InfracaoQuestionario', 'questionarios', 'tentativa__questionario__criador', 'tentativa__questionario__disciplina',
     'tentativa__questionario', 'tentativa__aluno'),

    ('quiz.PartidaQuiz', 'quiz', 'criador', 'disciplina', None, None),
    ('quiz.ItemPartida', 'quiz', 'partida__criador', 'partida__disciplina', None, None),
    ('quiz.Participacao', 'quiz', 'partida__criador', 'partida__disciplina', None, 'aluno'),
    ('quiz.RespostaQuiz', 'quiz', 'participacao__partida__criador', 'participacao__partida__disciplina', None, 'participacao__aluno'),

    ('provas.Prova', 'provas', 'criador', None, None, None),
    ('provas.VersaoProva', 'provas', 'prova__criador', None, None, None),
    ('provas.ItemVersao', 'provas', 'versao__prova__criador', None, None, None),
    ('provas.CorrecaoFolha', 'provas', 'versao__prova__criador', None, None, None),
    ('provas.ProvaBackup', 'provas', 'professor', None, None, None),

    ('registro_notas.RegistroNotas', 'notas', 'professor', 'disciplina', None, None),
    ('registro_notas.Periodo', 'notas', 'registro__professor', 'registro__disciplina', None, None),
    ('registro_notas.Atividade', 'notas', 'registro__professor', 'registro__disciplina', None, None),
    ('registro_notas.Nota', 'notas', 'atividade__registro__professor', 'atividade__registro__disciplina', None, None),
    ('academico.NotaAluno', 'notas', 'professor', 'disciplina', None, None),

    ('academico.Turma', 'turmas', 'professor', None, None, None),
    ('academico.Aviso', 'turmas', 'turma__professor', None, None, None),
    ('academico.Evento', 'turmas', 'turma__professor', None, None, None),
    ('academico.Instituicao', 'turmas', 'professor', None, None, None),
    ('academico.AreaConhecimento', 'turmas', 'professor', None, None, None),

    ('academico.Tutorial', 'tutoriais', 'professor', None, None, None),
]

PASTAS = {
    'aulas': 'Imagens das aulas',
    'questoes_imagens': 'Imagens de questões',
    'alternativas_imagens': 'Imagens de alternativas',
    'tutoriais': 'Imagens de tutoriais',
}


# ---------------------------------------------------------------- medidas brutas
def _tamanho_tabelas():
    """{nome da tabela: bytes} com os índices. None se o banco não informa (não é SQLite)."""
    if connection.vendor != 'sqlite':
        return None
    try:
        with connection.cursor() as c:
            c.execute("SELECT s.tbl_name, SUM(d.pgsize) FROM dbstat d JOIN sqlite_schema s ON s.name = d.name GROUP BY s.tbl_name")
            return {nome: int(t or 0) for nome, t in c.fetchall()}
    except Exception:
        return None


def _tamanho_banco():
    nome = settings.DATABASES['default'].get('NAME')
    if connection.vendor == 'sqlite' and nome and os.path.exists(str(nome)):
        return os.path.getsize(str(nome))
    return None


def _arquivos():
    """{caminho relativo a MEDIA_ROOT: bytes} de todos os arquivos enviados."""
    raiz = str(settings.MEDIA_ROOT)
    achados = {}
    if not os.path.isdir(raiz):
        return achados
    for pasta, _, nomes in os.walk(raiz):
        for n in nomes:
            if n.startswith('.'):
                continue
            caminho = os.path.join(pasta, n)
            try:
                achados[os.path.relpath(caminho, raiz).replace(os.sep, '/')] = os.path.getsize(caminho)
            except OSError:
                pass
    return achados


def _peso_texto(modelo):
    """Expressão: soma do tamanho dos campos de texto da linha + custo fixo."""
    partes = []
    for f in modelo._meta.fields:
        tipo = f.get_internal_type()
        if tipo in ('TextField', 'CharField', 'URLField', 'SlugField', 'EmailField'):
            partes.append(Coalesce(Length(f.name), Value(0)))
        elif tipo == 'JSONField':
            partes.append(Coalesce(Length(Cast(f.name, TextField())), Value(0)))
    expr = Value(CUSTO_LINHA, output_field=IntegerField())
    for p in partes:
        expr = expr + p
    return expr


# ---------------------------------------------------------------- cálculo
def _novo():
    return {'imagens': 0, 'n_imagens': 0, 'usadas': 0, 'compartilhadas': 0, 'dados': 0, 'linhas': 0, 'cat': defaultdict(int)}


def calcular():
    User = apps.get_model(settings.AUTH_USER_MODEL)
    tabelas = _tamanho_tabelas()
    prof = defaultdict(_novo)       # professor_id -> números
    disc = defaultdict(_novo)       # disciplina_id -> números
    quest = defaultdict(_novo)      # questionario_id -> números
    autor = defaultdict(_novo)      # usuário que gerou os dados
    por_categoria = defaultdict(int)
    por_tabela = []

    # ---------- dados do banco: rateio do tamanho de cada tabela ----------
    for rotulo, cat, p_prof, p_disc, p_quest, p_autor in TABELAS:
        try:
            modelo = apps.get_model(rotulo)
        except LookupError:
            continue
        campos = {'_p': F(p_prof)}
        if p_disc:
            campos['_d'] = F(p_disc)
        if p_quest:
            campos['_q'] = F(p_quest)
        campos['_a'] = F(p_autor or p_prof)
        grupos = list(modelo.objects.annotate(**campos).values(*campos)
                      .annotate(_n=Count('pk'), _w=Sum(_peso_texto(modelo))))
        peso_total = sum(g['_w'] or 0 for g in grupos)
        linhas = sum(g['_n'] for g in grupos)
        real = tabelas.get(modelo._meta.db_table) if tabelas is not None else None
        tamanho = real if real is not None else peso_total
        por_categoria[cat] += tamanho
        por_tabela.append({'tabela': modelo._meta.verbose_name_plural, 'categoria': cat, 'linhas': linhas, 'bytes': tamanho})
        if not peso_total:
            continue
        for g in grupos:
            b = tamanho * (g['_w'] or 0) / peso_total
            for alvo, chave in ((prof, g['_p']), (disc, g.get('_d')), (quest, g.get('_q')), (autor, g['_a'])):
                if chave is None:
                    continue
                alvo[chave]['dados'] += b
                alvo[chave]['linhas'] += g['_n']
                alvo[chave]['cat'][cat] += b

    # ---------- imagens: quem usa cada arquivo ----------
    arquivos = _arquivos()
    donos = defaultdict(set)        # arquivo -> {(professor_id, disciplina_id)}
    Questao = apps.get_model('questoes.Questao')
    Alternativa = apps.get_model('questoes.Alternativa')
    Tutorial = apps.get_model('academico.Tutorial')
    Aula = apps.get_model('academico.Aula')
    for nome, p, d in Questao.objects.exclude(imagem='').exclude(imagem__isnull=True).values_list('imagem', 'disciplina__professor', 'disciplina'):
        donos[nome].add((p, d))
    for nome, p, d in (Alternativa.objects.exclude(imagem='').exclude(imagem__isnull=True)
                       .values_list('imagem', 'questao__disciplina__professor', 'questao__disciplina')):
        donos[nome].add((p, d))
    for nome, p in Tutorial.objects.exclude(imagem='').exclude(imagem__isnull=True).values_list('imagem', 'professor'):
        donos[nome].add((p, None))
    # Imagens coladas no texto (pasta aulas/): procura o link /media/<arquivo> nos textos
    url = re.escape(settings.MEDIA_URL.rstrip('/') + '/')
    padrao = re.compile(url + r'([\w./-]+\.(?:png|jpe?g|gif|webp|svg))', re.I)
    textos = [
        Aula.objects.values_list('conteudo', 'disciplina__professor', 'disciplina'),
        Questao.objects.values_list('enunciado', 'disciplina__professor', 'disciplina'),
        Questao.objects.values_list('gabarito', 'disciplina__professor', 'disciplina'),
        Alternativa.objects.values_list('texto', 'questao__disciplina__professor', 'questao__disciplina'),
        Tutorial.objects.values_list('conteudo', 'professor', Value(None, output_field=IntegerField())),
    ]
    for consulta in textos:
        for texto, p, d in consulta.iterator():
            for nome in padrao.findall(texto or ''):
                donos[nome].add((p, d))

    # Imagens usadas pelas questões de cada questionário (não somam no total: as questões já contam no banco)
    img_questao = defaultdict(set)
    for q_pk, imagem, enun in Questao.objects.values_list('pk', 'imagem', 'enunciado'):
        if imagem:
            img_questao[q_pk].add(imagem)
        img_questao[q_pk].update(padrao.findall(enun or ''))
    for q_pk, imagem in Alternativa.objects.exclude(imagem='').exclude(imagem__isnull=True).values_list('questao', 'imagem'):
        img_questao[q_pk].add(imagem)

    pastas = defaultdict(lambda: {'n': 0, 'bytes': 0, 'sem_uso_n': 0, 'sem_uso_bytes': 0})
    sem_uso = []
    for nome, tam in arquivos.items():
        pasta = nome.split('/', 1)[0] if '/' in nome else '(raiz)'
        pastas[pasta]['n'] += 1
        pastas[pasta]['bytes'] += tam
        usos = donos.get(nome)
        if not usos:
            pastas[pasta]['sem_uso_n'] += 1
            pastas[pasta]['sem_uso_bytes'] += tam
            sem_uso.append({'arquivo': nome, 'bytes': tam})
            continue
        # Imagem usada por mais de um (ex.: disciplina clonada): o espaço é dividido entre eles,
        # para que a soma de todos bata com o total da pasta.
        ps = {u[0] for u in usos if u[0] is not None}
        ds = {u[1] for u in usos if u[1] is not None}
        for alvo, chaves in ((prof, ps), (autor, ps), (disc, ds)):
            for k in chaves:
                alvo[k]['imagens'] += tam / len(chaves)
                alvo[k]['n_imagens'] += 1
                alvo[k]['usadas'] += tam
                if len(chaves) > 1:
                    alvo[k]['compartilhadas'] += 1

    Questionario = apps.get_model('questoes.Questionario')
    questoes_do_q = defaultdict(set)
    for q, questao in apps.get_model('questoes.QuestaoQuestionario').objects.values_list('questionario', 'questao'):
        questoes_do_q[q].add(questao)
    for q, conj in questoes_do_q.items():
        nomes = set().union(*(img_questao.get(x, set()) for x in conj)) if conj else set()
        quest[q]['imagens'] = sum(arquivos.get(n, 0) for n in nomes)
        quest[q]['n_imagens'] = sum(1 for n in nomes if n in arquivos)

    # ---------- montagem ----------
    usuarios = {u.pk: u for u in User.objects.filter(pk__in=set(prof) | set(autor))}
    Disciplina = apps.get_model('academico.Disciplina')
    disciplinas = {d.pk: d for d in Disciplina.objects.filter(pk__in=list(disc)).select_related('professor')}

    def _linha(numeros, **extra):
        imagens = round(numeros['imagens'])
        return {'imagens': imagens, 'n_imagens': numeros['n_imagens'], 'usadas': numeros['usadas'],
                'compartilhadas': numeros['compartilhadas'], 'dados': round(numeros['dados']),
                'total': imagens + round(numeros['dados']), 'linhas': numeros['linhas'],
                'cat': {c: round(v) for c, v in numeros['cat'].items()},
                'outros': round(sum(v for c, v in numeros['cat'].items() if c not in ('disciplinas', 'questoes', 'questionarios'))),
                'avaliacoes': round(numeros['cat'].get('questionarios', 0) + numeros['cat'].get('quiz', 0)), **extra}

    professores = sorted(
        (_linha(n, usuario=usuarios[p]) for p, n in prof.items() if p in usuarios),
        key=lambda x: -x['total'])
    lista_disc = sorted(
        (_linha(n, disciplina=disciplinas[d]) for d, n in disc.items() if d in disciplinas),
        key=lambda x: -x['total'])
    qs = {q.pk: q for q in Questionario.objects.filter(pk__in=list(quest)).select_related('criador', 'disciplina')
                                       .annotate(n_entregas=Count('tentativas', distinct=True))}
    lista_quest = sorted(
        (_linha(n, questionario=qs[q]) for q, n in quest.items() if q in qs),
        key=lambda x: (-x['dados'], -x['imagens']))
    for item in lista_quest:              # imagens das questões são referência, não somam
        item['total'] = item['dados']
    lista_usuarios = sorted(
        (_linha(n, usuario=usuarios[u]) for u, n in autor.items() if u in usuarios),
        key=lambda x: -x['total'])

    total_midia = sum(arquivos.values())
    total_dados = round(sum(por_categoria.values()))
    banco = _tamanho_banco()
    categorias = [{'chave': c, 'nome': nome, 'icone': ic, 'bytes': round(por_categoria.get(c, 0)),
                   'pct': round(100 * por_categoria.get(c, 0) / total_dados, 1) if total_dados else 0}
                  for c, nome, ic in CATEGORIAS]
    return {
        'total_midia': total_midia,
        'n_arquivos': len(arquivos),
        'total_dados': total_dados,
        'banco_arquivo': banco,
        'banco_sistema': (banco - total_dados) if banco else None,    # login, permissões, sessões, histórico etc.
        'total_geral': total_midia + (banco or total_dados),
        'rateio_real': tabelas is not None,
        'pastas': sorted(({'pasta': k, 'nome': PASTAS.get(k, k), **v} for k, v in pastas.items()), key=lambda x: -x['bytes']),
        'sem_uso': sorted(sem_uso, key=lambda x: -x['bytes']),
        'sem_uso_bytes': sum(x['bytes'] for x in sem_uso),
        'categorias': categorias,
        'tabelas': sorted(por_tabela, key=lambda x: -x['bytes']),
        'professores': professores,
        'disciplinas': lista_disc,
        'questionarios': lista_quest,
        'usuarios': lista_usuarios,
    }


def resumo(recalcular=False):
    """Resultado guardado por 10 minutos (varrer arquivos e textos a cada visita é desnecessário)."""
    from django.utils import timezone
    dados = None if recalcular else cache.get(CHAVE_CACHE)
    if dados is None:
        dados = calcular()
        dados['calculado_em'] = timezone.now()
        cache.set(CHAVE_CACHE, dados, 600)
    return dados


def do_professor(user, dados=None):
    """Linha de um professor (para a página de indicadores dele)."""
    dados = dados or resumo()
    return next((p for p in dados['professores'] if p['usuario'].pk == user.pk), None)
