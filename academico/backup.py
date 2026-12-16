# Path: academico/backup.py
"""
Backup completo do professor (cópia de segurança de toda a estrutura dele) e restauração.

ARQUIVO .zip
  manifesto.json  formato, versão, data, professor e contagens
  dados.json      {"usuarios": [...], "objetos": [...]} (serializador do Django, na ordem de dependência)
  media/...       só os arquivos usados por esse conteúdo (campos de imagem e imagens citadas nos textos)
  LEIA-ME.txt

O QUE ENTRA (tudo ligado ao professor): áreas, instituições, disciplinas, turmas, aulas (vídeos,
PDFs, links, comentários), alunos das turmas (sem senha), aulas lidas, tutoriais, avisos, eventos,
notas, questões e alternativas, questionários (valores, público-alvo, tentativas, respostas,
infrações), quizzes por aula, partidas do quiz ao vivo (itens, participações, respostas) e o
Registro de Notas (regime, períodos, atividades e notas lançadas pelo professor; as automáticas
de questionário/quiz não entram: voltam sozinhas na sincronização).

RESTAURAÇÃO: "restaura o que falta, nunca altera nem apaga o que existe".
  - Registros com UUID: se já existe um na conta, é mantido como está; se não existe, é recriado.
    (Se o UUID existe mas é de outro professor, cria uma cópia com UUID novo.)
  - Registros "parte de outro" (alternativas da questão, questões do questionário, respostas da
    tentativa, vídeos da aula...): recriados só junto com o registro principal. Assim uma questão
    que ainda existe não ganha alternativas antigas repetidas.
  - Vínculos (aluno-turma, turma-disciplina...) só são acrescentados quando um dos lados foi recriado.
  - Alunos: reconhecidos pelo login. Conta inexistente é recriada SEM senha (o backup não guarda senhas).
  - Arquivos: nunca sobrescreve; nome ocupado por outro arquivo → nome novo e referências ajustadas.
  - Tudo em uma transação; simular=True faz o mesmo processo e desfaz no fim (prévia).
"""
import hashlib
import io
import json
import os
import re
import secrets
import zipfile
from collections import OrderedDict, defaultdict
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models, transaction
from django.utils import timezone

FORMATO = 'docente-web-backup'
VERSAO = 1

# Limites ao ler um arquivo enviado (proteção contra zip malformado/gigante)
MAX_MEMBROS = 50_000
MAX_DESCOMPACTADO = 4 * 1024 ** 3     # 4 GiB
MAX_JSON = 512 * 1024 ** 2            # 512 MiB

# Ordem de dependência (quem é referenciado vem antes) e regras de cada modelo.
#   dono: caminho até o professor (registros com UUID; decide se "já é seu")
#   pai:  registro "parte de outro": só é recriado junto com o pai
#   casar: campos para achar o equivalente já existente (quando o pai existe)
MODELOS = OrderedDict([
    ('academico.AreaConhecimento',     {'rotulo': 'Áreas do conhecimento', 'dono': 'professor'}),
    ('academico.Instituicao',          {'rotulo': 'Instituições', 'dono': 'professor'}),
    ('academico.Disciplina',           {'rotulo': 'Disciplinas', 'dono': 'professor'}),
    ('academico.Turma',                {'rotulo': 'Turmas', 'dono': 'professor'}),
    ('academico.Aula',                 {'rotulo': 'Aulas', 'dono': 'disciplina__professor'}),
    ('academico.Video',                {'rotulo': 'Vídeos das aulas', 'pai': 'aula', 'casar': ('aula', 'url')}),
    ('academico.PDF',                  {'rotulo': 'PDFs das aulas', 'pai': 'aula', 'casar': ('aula', 'link')}),
    ('academico.LinkUtil',             {'rotulo': 'Links úteis das aulas', 'pai': 'aula', 'casar': ('aula', 'url')}),
    ('academico.ComentarioContextual', {'rotulo': 'Comentários nas aulas', 'dono': 'aula__disciplina__professor'}),
    ('academico.Aluno',                {'rotulo': 'Alunos'}),                       # regra própria
    ('academico.AulaLida',             {'rotulo': 'Aulas lidas pelos alunos', 'pai': 'aula', 'casar': ('aluno', 'aula')}),
    ('academico.Tutorial',             {'rotulo': 'Tutoriais', 'dono': 'professor'}),
    ('academico.Aviso',                {'rotulo': 'Avisos', 'dono': 'turma__professor'}),
    ('academico.Evento',               {'rotulo': 'Eventos', 'dono': 'turma__professor'}),
    ('academico.NotaAluno',            {'rotulo': 'Notas lançadas', 'pai': 'aluno', 'casar': ('aluno', 'disciplina', 'titulo')}),
    ('questoes.Questao',               {'rotulo': 'Questões', 'dono': 'criador'}),
    ('questoes.Alternativa',           {'rotulo': 'Alternativas', 'pai': 'questao', 'casar': 'posicao'}),
    ('questoes.Questionario',          {'rotulo': 'Questionários', 'dono': 'criador'}),
    ('questoes.QuestaoQuestionario',   {'rotulo': 'Questões nos questionários', 'pai': 'questionario', 'casar': ('questionario', 'questao')}),
    ('questoes.ExcecaoAlunoQuestionario', {'rotulo': 'Público-alvo dos questionários', 'pai': 'questionario', 'casar': ('questionario', 'aluno')}),
    ('questoes.TentativaQuestionario', {'rotulo': 'Tentativas de questionário', 'pai': 'questionario', 'casar': ('questionario', 'aluno')}),
    ('questoes.InfracaoQuestionario',  {'rotulo': 'Infrações', 'pai': 'tentativa'}),
    ('questoes.RespostaQuestao',       {'rotulo': 'Respostas de questionário', 'pai': 'tentativa', 'casar': ('tentativa', 'questao')}),
    ('questoes.QuizCapitulo',          {'rotulo': 'Quizzes das aulas', 'dono': 'aula__disciplina__professor'}),
    ('questoes.TentativaQuiz',         {'rotulo': 'Tentativas de quiz das aulas', 'pai': 'quiz', 'casar': ('quiz', 'aluno')}),
    ('questoes.RespostaQuestaoQuiz',   {'rotulo': 'Respostas de quiz das aulas', 'pai': 'tentativa'}),
    ('quiz.PartidaQuiz',               {'rotulo': 'Partidas do quiz ao vivo', 'dono': 'criador'}),
    ('quiz.ItemPartida',               {'rotulo': 'Questões das partidas', 'pai': 'partida', 'casar': ('partida', 'questao')}),
    ('quiz.Participacao',              {'rotulo': 'Participações no quiz ao vivo', 'pai': 'partida', 'casar': ('partida', 'aluno')}),
    ('quiz.RespostaQuiz',              {'rotulo': 'Respostas do quiz ao vivo', 'pai': 'participacao', 'casar': ('participacao', 'item')}),
    # Registro de Notas: só o que o professor lançou (atividades automáticas voltam sozinhas, na sincronização)
    ('registro_notas.RegistroNotas',   {'rotulo': 'Registros de notas', 'dono': 'professor'}),
    ('registro_notas.Periodo',         {'rotulo': 'Períodos dos registros de notas', 'pai': 'registro', 'casar': ('registro', 'ordem')}),
    ('registro_notas.Atividade',       {'rotulo': 'Atividades lançadas no registro de notas', 'dono': 'registro__professor'}),
    ('registro_notas.Nota',            {'rotulo': 'Notas lançadas no registro de notas', 'pai': 'atividade', 'casar': ('atividade', 'aluno')}),
])

# Campos que apontam para o professor dono do conteúdo (na restauração: quem está restaurando)
CAMPOS_DONO = {'professor', 'criador'}


class _Codificador(DjangoJSONEncoder):
    """Como o do Django, mas sem cortar as datas em milissegundos (cópia fiel)."""
    def default(self, o):
        import datetime
        if isinstance(o, (datetime.datetime, datetime.time)):
            return o.isoformat()
        return super().default(o)


class BackupInvalido(Exception):
    """Arquivo enviado não é um backup válido (mensagem amigável para o usuário)."""


def _modelo(rotulo):
    return apps.get_model(rotulo)


def _url_media():
    return settings.MEDIA_URL if settings.MEDIA_URL.startswith('/') else '/' + settings.MEDIA_URL


# =====================================================================
# EXPORTAÇÃO
# =====================================================================

def _consultas(professor):
    """Querysets de tudo o que pertence ao professor, na ordem de MODELOS."""
    M = _modelo
    disciplinas = M('academico.Disciplina').objects.filter(professor=professor)
    turmas = M('academico.Turma').objects.filter(professor=professor)
    aulas = M('academico.Aula').objects.filter(disciplina__in=disciplinas)
    questionarios = M('questoes.Questionario').objects.filter(criador=professor)
    partidas = M('quiz.PartidaQuiz').objects.filter(criador=professor)
    quizzes = M('questoes.QuizCapitulo').objects.filter(aula__in=aulas)
    Questao = M('questoes.Questao')
    # As do professor + as que o conteúdo dele usa (ex.: questão de outro usada num questionário)
    questoes = Questao.objects.filter(
        models.Q(criador=professor)
        | models.Q(pk__in=M('questoes.QuestaoQuestionario').objects.filter(questionario__in=questionarios).values('questao'))
        | models.Q(pk__in=M('quiz.ItemPartida').objects.filter(partida__in=partidas).values('questao'))
        | models.Q(pk__in=quizzes.values('questoes'))
    ).distinct()
    tentativas = M('questoes.TentativaQuestionario').objects.filter(questionario__in=questionarios)
    tent_quiz = M('questoes.TentativaQuiz').objects.filter(quiz__in=quizzes)
    participacoes = M('quiz.Participacao').objects.filter(partida__in=partidas)
    Aluno = M('academico.Aluno')
    alunos = Aluno.objects.filter(
        models.Q(turmas__in=turmas)
        | models.Q(pk__in=M('questoes.ExcecaoAlunoQuestionario').objects.filter(questionario__in=questionarios).values('aluno'))
        | models.Q(pk__in=M('academico.NotaAluno').objects.filter(professor=professor).values('aluno'))
    ).distinct()
    registros = M('registro_notas.RegistroNotas').objects.filter(professor=professor)
    atividades_rn = M('registro_notas.Atividade').objects.filter(registro__in=registros, origem='MANUAL')
    areas = M('academico.AreaConhecimento').objects.filter(
        models.Q(professor=professor) | models.Q(pk__in=disciplinas.values('area'))).distinct()

    return OrderedDict([
        ('academico.AreaConhecimento', areas),
        ('academico.Instituicao', M('academico.Instituicao').objects.filter(
            models.Q(professor=professor) | models.Q(pk__in=turmas.values('instituicao'))).distinct()),
        ('academico.Disciplina', disciplinas),
        ('academico.Turma', turmas),
        ('academico.Aula', aulas),
        ('academico.Video', M('academico.Video').objects.filter(aula__in=aulas)),
        ('academico.PDF', M('academico.PDF').objects.filter(aula__in=aulas)),
        ('academico.LinkUtil', M('academico.LinkUtil').objects.filter(aula__in=aulas)),
        ('academico.ComentarioContextual', M('academico.ComentarioContextual').objects.filter(aula__in=aulas)),
        ('academico.Aluno', alunos),
        ('academico.AulaLida', M('academico.AulaLida').objects.filter(aula__in=aulas, aluno__in=alunos)),
        ('academico.Tutorial', M('academico.Tutorial').objects.filter(professor=professor)),
        ('academico.Aviso', M('academico.Aviso').objects.filter(turma__in=turmas)),
        ('academico.Evento', M('academico.Evento').objects.filter(turma__in=turmas)),
        ('academico.NotaAluno', M('academico.NotaAluno').objects.filter(professor=professor)),
        ('questoes.Questao', questoes),
        ('questoes.Alternativa', M('questoes.Alternativa').objects.filter(questao__in=questoes)),
        ('questoes.Questionario', questionarios),
        ('questoes.QuestaoQuestionario', M('questoes.QuestaoQuestionario').objects.filter(questionario__in=questionarios)),
        ('questoes.ExcecaoAlunoQuestionario', M('questoes.ExcecaoAlunoQuestionario').objects.filter(questionario__in=questionarios)),
        ('questoes.TentativaQuestionario', tentativas),
        ('questoes.InfracaoQuestionario', M('questoes.InfracaoQuestionario').objects.filter(tentativa__in=tentativas)),
        ('questoes.RespostaQuestao', M('questoes.RespostaQuestao').objects.filter(tentativa__in=tentativas)),
        ('questoes.QuizCapitulo', quizzes),
        ('questoes.TentativaQuiz', tent_quiz),
        ('questoes.RespostaQuestaoQuiz', M('questoes.RespostaQuestaoQuiz').objects.filter(tentativa__in=tent_quiz)),
        ('quiz.PartidaQuiz', partidas),
        ('quiz.ItemPartida', M('quiz.ItemPartida').objects.filter(partida__in=partidas)),
        ('quiz.Participacao', participacoes),
        ('quiz.RespostaQuiz', M('quiz.RespostaQuiz').objects.filter(participacao__in=participacoes)),
        ('registro_notas.RegistroNotas', registros),
        ('registro_notas.Periodo', M('registro_notas.Periodo').objects.filter(registro__in=registros)),
        ('registro_notas.Atividade', atividades_rn),
        ('registro_notas.Nota', M('registro_notas.Nota').objects.filter(atividade__in=atividades_rn, aluno__in=alunos)),
    ])


def resumo_do_professor(professor):
    """Contagens do que entraria no backup (para o painel)."""
    return [(MODELOS[r]['rotulo'], qs.count()) for r, qs in _consultas(professor).items()]


def _campos_de_arquivo(modelo):
    return [f for f in modelo._meta.concrete_fields if isinstance(f, models.FileField)]


def _campos_de_texto(modelo):
    return [f for f in modelo._meta.concrete_fields
            if isinstance(f, (models.CharField, models.TextField)) and not isinstance(f, models.FileField)]


def _arquivos_citados(texto):
    """Caminhos relativos à MEDIA citados num texto (/media/aulas/x.png → aulas/x.png)."""
    if not texto or _url_media() not in texto:
        return set()
    padrao = re.escape(_url_media()) + r'''([^\s"'<>()\[\]]+)'''
    return {unquote(m) for m in re.findall(padrao, texto)}


def _caminho_seguro_media(relativo):
    """Caminho absoluto dentro da MEDIA_ROOT, ou None se sair dela."""
    raiz = os.path.realpath(settings.MEDIA_ROOT)
    alvo = os.path.realpath(os.path.join(raiz, relativo))
    return alvo if alvo.startswith(raiz + os.sep) else None


def exportar(professor, destino):
    """Grava o backup .zip do professor em `destino` (arquivo binário aberto). Retorna o manifesto."""
    consultas = _consultas(professor)
    objetos, contagens, arquivos = [], OrderedDict(), set()
    ids = defaultdict(set)
    usuarios_ids = set()

    for rotulo, qs in consultas.items():
        modelo = _modelo(rotulo)
        dados = serializers.serialize('python', qs.order_by('pk'))
        ids[rotulo] = {d['pk'] for d in dados}
        contagens[MODELOS[rotulo]['rotulo']] = len(dados)
        campos_arquivo = [f.name for f in _campos_de_arquivo(modelo)]
        campos_texto = [f.name for f in _campos_de_texto(modelo)]
        for d in dados:
            campos = d['fields']
            for nome in campos_arquivo:
                if campos.get(nome):
                    arquivos.add(campos[nome])
            for nome in campos_texto:
                arquivos |= _arquivos_citados(campos.get(nome))
            for f in modelo._meta.concrete_fields:
                if f.is_relation and f.related_model == get_user_model() and f.name not in CAMPOS_DONO and campos.get(f.name):
                    usuarios_ids.add(campos[f.name])
        objetos.extend(dados)

    # Vínculos muitos-para-muitos só com o que está no backup (ex.: aluno também em turmas de outro professor)
    for d in objetos:
        modelo = _modelo(d['model'])
        for f in modelo._meta.many_to_many:
            if f.name in d['fields']:
                alvo = f.related_model._meta.label
                d['fields'][f.name] = [pk for pk in d['fields'][f.name] if pk in ids.get(alvo, ())]

    usuarios = [
        {'pk': u.pk, 'username': u.username, 'first_name': u.first_name, 'last_name': u.last_name,
         'email': u.email, 'tipo_usuario': getattr(u, 'tipo_usuario', ''), 'uuid': str(getattr(u, 'uuid', '') or ''),
         'is_active': u.is_active}
        for u in get_user_model().objects.filter(pk__in=usuarios_ids).exclude(pk=professor.pk).order_by('pk')
    ]

    manifesto = {
        'formato': FORMATO, 'versao': VERSAO,
        'gerado_em': timezone.localtime().isoformat(),
        'professor': {'id': professor.pk, 'username': professor.username,
                      'nome': professor.get_full_name(), 'email': professor.email},
        'contagens': contagens,
        'usuarios_alunos': len(usuarios),
    }

    with zipfile.ZipFile(destino, 'w', zipfile.ZIP_DEFLATED) as z:
        incluidos = 0
        for relativo in sorted(arquivos):
            caminho = _caminho_seguro_media(relativo)
            if caminho and os.path.isfile(caminho):
                z.write(caminho, f"media/{PurePosixPath(relativo).as_posix()}")
                incluidos += 1
        manifesto['arquivos'] = incluidos
        manifesto['arquivos_ausentes'] = len(arquivos) - incluidos
        z.writestr('dados.json', json.dumps({'usuarios': usuarios, 'objetos': objetos},
                                            cls=_Codificador, ensure_ascii=False))
        z.writestr('manifesto.json', json.dumps(manifesto, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2))
        z.writestr('LEIA-ME.txt', _leia_me(manifesto))
    return manifesto


def _leia_me(manifesto):
    linhas = [
        "BACKUP DO DOCENTE WEB",
        "=====================",
        f"Professor: {manifesto['professor']['nome'] or manifesto['professor']['username']} ({manifesto['professor']['username']})",
        f"Gerado em: {manifesto['gerado_em']}",
        "",
        "Conteúdo:",
        *[f"  - {rotulo}: {qtd}" for rotulo, qtd in manifesto['contagens'].items()],
        f"  - Arquivos de mídia: {manifesto['arquivos']}",
        "",
        "Para restaurar: Docente Web > menu do seu nome > Meus backups > Restaurar backup.",
        "A restauração recria o que estiver faltando e não altera nem apaga nada do que já existe.",
        "As senhas dos alunos não ficam no backup: contas de alunos recriadas precisam de senha nova.",
        "",
        "Arquivos: dados.json (registros), manifesto.json (resumo) e a pasta media/ (imagens usadas).",
        "Guarde este arquivo em local seguro: ele contém nomes e e-mails dos seus alunos.",
    ]
    return "\n".join(linhas) + "\n"


# =====================================================================
# RESTAURAÇÃO
# =====================================================================

def ler_backup(caminho_zip):
    """Abre e valida o .zip. Retorna (manifesto, dados, ZipFile aberto). Levanta BackupInvalido."""
    try:
        z = zipfile.ZipFile(caminho_zip)
    except (zipfile.BadZipFile, OSError):
        raise BackupInvalido("O arquivo enviado não é um .zip válido.")
    membros = z.infolist()
    if len(membros) > MAX_MEMBROS or sum(m.file_size for m in membros) > MAX_DESCOMPACTADO:
        z.close()
        raise BackupInvalido("O arquivo é grande demais para ser um backup do Docente Web.")
    nomes = {m.filename for m in membros}
    if 'manifesto.json' not in nomes or 'dados.json' not in nomes:
        z.close()
        raise BackupInvalido("Este .zip não é um backup do Docente Web (faltam manifesto.json e dados.json). "
                             "Backups gerados pela versão antiga do sistema não podem ser restaurados.")
    try:
        if z.getinfo('dados.json').file_size > MAX_JSON:
            raise BackupInvalido("Os dados do backup são grandes demais.")
        manifesto = json.loads(z.read('manifesto.json'))
        dados = json.loads(z.read('dados.json'))
    except (ValueError, KeyError, zipfile.BadZipFile):
        z.close()
        raise BackupInvalido("O backup está corrompido (não foi possível ler os dados).")
    if manifesto.get('formato') != FORMATO or not isinstance(manifesto.get('versao'), int) or manifesto['versao'] > VERSAO:
        z.close()
        raise BackupInvalido("Formato de backup desconhecido ou de uma versão mais nova do sistema.")
    if not isinstance(dados, dict) or not isinstance(dados.get('objetos'), list) or not isinstance(dados.get('usuarios'), list):
        z.close()
        raise BackupInvalido("O backup está corrompido (estrutura dos dados inválida).")
    # Campos do manifesto usados nas telas: sempre presentes e do tipo certo
    prof = manifesto.get('professor') if isinstance(manifesto.get('professor'), dict) else {}
    manifesto['professor'] = {'id': prof.get('id'), 'username': str(prof.get('username') or '?'),
                              'nome': str(prof.get('nome') or ''), 'email': str(prof.get('email') or '')}
    manifesto['gerado_em'] = str(manifesto.get('gerado_em') or '')
    return manifesto, dados, z


class _Desfazer(Exception):
    """Usada para desfazer a transação na simulação (prévia)."""


class Restauracao:
    def __init__(self, professor, manifesto, dados, zip_aberto):
        self.professor = professor
        self.prof_antigo = (manifesto.get('professor') or {}).get('id')
        self.dados = dados
        self.zip = zip_aberto
        self.mapa = defaultdict(dict)        # rótulo -> {pk antigo: pk novo}
        self.novos = defaultdict(set)        # rótulo -> {pk antigo} recriados agora
        self.usuarios = {}                   # pk antigo -> pk novo
        self.usuarios_novos = set()          # pk antigo das contas recriadas
        self.relatorio = OrderedDict((MODELOS[r]['rotulo'], {'novos': 0, 'existentes': 0, 'ignorados': 0}) for r in MODELOS)
        self.contas_sem_senha = []           # alunos cujas contas foram recriadas
        self.contas_ignoradas = []
        self.renomear = {}                   # caminho media antigo -> novo
        self.arquivos_gravados = []          # para remover se algo falhar
        self.arquivos = {'novos': 0, 'existentes': 0, 'renomeados': 0}
        self.avisos = []

    # ---------- arquivos ----------
    def _planejar_arquivos(self):
        """Decide o destino de cada arquivo do backup (sem gravar nada)."""
        self.plano_arquivos = []
        for info in self.zip.infolist():
            nome = info.filename
            if info.is_dir() or not nome.startswith('media/'):
                continue
            relativo = PurePosixPath(nome[len('media/'):])
            if relativo.is_absolute() or '..' in relativo.parts or not relativo.parts:
                continue
            relativo = relativo.as_posix()
            destino = _caminho_seguro_media(relativo)
            if not destino:
                continue
            if os.path.exists(destino):
                if _sha256_arquivo(destino) == _sha256_zip(self.zip, nome):
                    self.arquivos['existentes'] += 1
                    continue
                # nome ocupado por outro arquivo: grava com nome novo
                p = PurePosixPath(relativo)
                while True:
                    novo = (p.parent / f"{p.stem}_restaurado_{secrets.token_hex(3)}{p.suffix}").as_posix()
                    destino = _caminho_seguro_media(novo)
                    if destino and not os.path.exists(destino):
                        break
                self.renomear[relativo] = novo
                self.arquivos['renomeados'] += 1
            else:
                self.arquivos['novos'] += 1
            self.plano_arquivos.append((nome, destino))

    def _gravar_arquivos(self):
        for nome, destino in self.plano_arquivos:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            with self.zip.open(nome) as origem, open(destino, 'xb') as saida:   # 'x': nunca sobrescreve
                while bloco := origem.read(1024 * 1024):
                    saida.write(bloco)
            self.arquivos_gravados.append(destino)

    def _ajustar_texto(self, valor):
        if not valor or not self.renomear or _url_media() not in valor:
            return valor
        for antigo, novo in self.renomear.items():
            valor = valor.replace(_url_media() + antigo, _url_media() + novo)
        return valor

    # ---------- usuários (alunos) ----------
    def _restaurar_usuarios(self):
        Usuario = get_user_model()
        for u in self.dados['usuarios']:
            username = (u.get('username') or '').strip()
            if not username:
                continue
            existente = Usuario.objects.filter(username=username).first()
            if existente:
                if getattr(existente, 'tipo_usuario', 'ALUNO') == 'ALUNO':
                    self.usuarios[u['pk']] = existente.pk
                else:
                    self.contas_ignoradas.append(username)
                continue
            novo = Usuario(username=username, first_name=u.get('first_name', '')[:150],
                           last_name=u.get('last_name', '')[:150], email=u.get('email', ''),
                           is_active=bool(u.get('is_active', True)))
            if hasattr(novo, 'tipo_usuario'):
                novo.tipo_usuario = 'ALUNO'
            if u.get('uuid') and hasattr(novo, 'uuid') and not Usuario.objects.filter(uuid=u['uuid']).exists():
                novo.uuid = u['uuid']
            novo.set_unusable_password()
            novo.save()
            self.usuarios[u['pk']] = novo.pk
            self.usuarios_novos.add(u['pk'])
            self.contas_sem_senha.append({'username': username, 'nome': f"{novo.first_name} {novo.last_name}".strip()})

    # ---------- registros ----------
    def _valor_relacao(self, campo, valor):
        """pk novo para um campo de relação; (ok, valor)."""
        if valor is None:
            return True, None
        if campo.related_model == get_user_model():
            if campo.name in CAMPOS_DONO:
                return (True, self.professor.pk) if valor == self.prof_antigo else (False, None)
            return (valor in self.usuarios), self.usuarios.get(valor)
        rotulo = campo.related_model._meta.label
        if rotulo in self.mapa and valor in self.mapa[rotulo]:
            return True, self.mapa[rotulo][valor]
        return False, None

    def _liga_a_recriado(self, modelo, campos):
        for f in modelo._meta.concrete_fields:
            if not f.is_relation or campos.get(f.name) is None or f.related_model == modelo:
                continue
            if f.related_model == get_user_model():
                if campos[f.name] in self.usuarios_novos:
                    return True
            elif campos[f.name] in self.novos.get(f.related_model._meta.label, ()):
                return True
        return False

    def _e_do_professor(self, modelo, regras, pk):
        return modelo.objects.filter(pk=pk, **{regras['dono']: self.professor}).exists()

    def _restaurar_objetos(self):
        por_modelo = defaultdict(list)
        for d in self.dados['objetos']:
            if d.get('model') and d['model'].lower() in {r.lower() for r in MODELOS}:
                por_modelo[d['model'].lower()].append(d)
        self.pendencias_m2m = []
        self.pendencias_auto = []    # autorreferência (questão "variação de")

        for rotulo, regras in MODELOS.items():
            modelo = _modelo(rotulo)
            nome_rel = regras['rotulo']
            posicoes = defaultdict(int)
            for d in sorted(por_modelo.get(rotulo.lower(), []), key=lambda x: x['pk']):
                antigo, campos = d['pk'], d['fields']
                if rotulo == 'academico.Aluno':
                    self._restaurar_aluno(modelo, d)
                    continue

                # Valores (relações remapeadas)
                valores, faltou_obrigatorio = {}, False
                for f in modelo._meta.concrete_fields:
                    if f.primary_key or f.name not in campos:
                        continue
                    bruto = campos[f.name]
                    if f.is_relation:
                        if f.related_model == modelo:          # autorreferência: resolve no fim
                            if bruto is not None:
                                self.pendencias_auto.append((modelo, antigo, f.attname, bruto))
                            valores[f.attname] = None
                            continue
                        ok, novo_pk = self._valor_relacao(f, bruto)
                        if not ok and bruto is not None:
                            if not f.null:
                                faltou_obrigatorio = True
                                break
                            novo_pk = None
                        valores[f.attname] = novo_pk
                    else:
                        valor = f.to_python(bruto) if bruto is not None else None
                        if isinstance(f, models.FileField) and valor:
                            valor = self.renomear.get(valor, valor)
                        elif isinstance(valor, str):
                            valor = self._ajustar_texto(valor)
                        valores[f.attname] = valor
                if faltou_obrigatorio:
                    # ex.: questão de outro professor que o conteúdo usava: vale se ainda existir
                    achado = (modelo.objects.filter(uuid=campos['uuid']).values_list('pk', flat=True).first()
                              if campos.get('uuid') and 'dono' in regras else None)
                    if achado:
                        self.mapa[rotulo][antigo] = achado
                        self.relatorio[nome_rel]['existentes'] += 1
                    else:
                        self.relatorio[nome_rel]['ignorados'] += 1
                    continue

                # Já existe?
                existente_pk = self._procurar_existente(modelo, regras, campos, valores, posicoes)
                if existente_pk == 'IGNORAR':
                    self.relatorio[nome_rel]['ignorados'] += 1
                    continue
                if existente_pk == 'MANTER':
                    self.relatorio[nome_rel]['existentes'] += 1
                    continue
                if existente_pk:
                    self.mapa[rotulo][antigo] = existente_pk
                    self.relatorio[nome_rel]['existentes'] += 1
                    # vínculos de um registro existente: só com o que for recriado agora
                    for f in modelo._meta.many_to_many:
                        if f.name in campos and f.remote_field.through._meta.auto_created:
                            self.pendencias_m2m.append((modelo, existente_pk, f, campos[f.name], False))
                    continue

                novo = self._criar(modelo, rotulo, valores)
                self.mapa[rotulo][antigo] = novo.pk
                self.novos[rotulo].add(antigo)
                self.relatorio[nome_rel]['novos'] += 1
                for f in modelo._meta.many_to_many:
                    if f.name in campos and f.remote_field.through._meta.auto_created:
                        self.pendencias_m2m.append((modelo, novo.pk, f, campos[f.name], True))

        # Autorreferências e vínculos muitos-para-muitos
        for modelo, antigo, attname, alvo in self.pendencias_auto:
            rotulo = modelo._meta.label
            if antigo in self.novos[rotulo] and alvo in self.mapa[rotulo]:
                modelo.objects.filter(pk=self.mapa[rotulo][antigo]).update(**{attname: self.mapa[rotulo][alvo]})
        for modelo, pk, campo, alvos, objeto_novo in self.pendencias_m2m:
            rotulo_alvo = campo.related_model._meta.label
            ids = [self.mapa[rotulo_alvo][a] for a in alvos if a in self.mapa.get(rotulo_alvo, {})
                   and (objeto_novo or a in self.novos.get(rotulo_alvo, ()))]
            if ids:
                getattr(modelo.objects.get(pk=pk), campo.name).add(*ids)

    def _procurar_existente(self, modelo, regras, campos, valores, posicoes):
        """pk do equivalente já existente, None para criar, 'MANTER' (o principal existe: não
        acrescenta nada e não há equivalente a mapear) ou 'IGNORAR' (não dá para restaurar)."""
        rotulo = modelo._meta.label
        uuid_valor = valores.get('uuid')
        if regras.get('pai'):
            campo_pai = modelo._meta.get_field(regras['pai'])
            if self._liga_a_recriado(modelo, campos):
                # Algo a que ele se liga foi recriado agora (o pai, ou ex.: a conta do aluno):
                # ele tinha sumido junto, então volta, a menos que já exista um equivalente.
                casar = regras.get('casar')
                if isinstance(casar, tuple):
                    filtro = {modelo._meta.get_field(n).attname: valores.get(modelo._meta.get_field(n).attname) for n in casar}
                    achado = modelo.objects.filter(**filtro).values_list('pk', flat=True).first()
                    if achado:
                        return achado
                return None
            # pai já existia: só mapeia para o equivalente (nunca acrescenta)
            if uuid_valor:
                achado = modelo.objects.filter(uuid=uuid_valor).values_list('pk', flat=True).first()
                if achado:
                    return achado
            casar = regras.get('casar')
            if casar == 'posicao':
                pai_pk = valores.get(campo_pai.attname)
                posicao = posicoes[pai_pk]
                posicoes[pai_pk] += 1
                irmaos = list(modelo.objects.filter(**{campo_pai.attname: pai_pk}).order_by('pk').values_list('pk', flat=True))
                return irmaos[posicao] if posicao < len(irmaos) else 'MANTER'
            if casar:
                filtro = {}
                for nome in casar:
                    f = modelo._meta.get_field(nome)
                    filtro[f.attname] = valores.get(f.attname)
                achado = modelo.objects.filter(**filtro).values_list('pk', flat=True).first()
                return achado or 'MANTER'
            return 'MANTER'

        if uuid_valor:
            existente = modelo.objects.filter(uuid=uuid_valor).values_list('pk', flat=True).first()
            if existente:
                if self._e_do_professor(modelo, regras, existente):
                    return existente
                dono_campo = regras['dono'] if '__' not in regras['dono'] else None
                if dono_campo and campos.get(dono_campo) != self.prof_antigo:
                    return existente   # conteúdo de outro professor que o backup só referenciava
                valores['uuid'] = None  # UUID de outro professor: cria uma cópia com UUID novo
        return None

    def _criar(self, modelo, rotulo, valores):
        import uuid as uuid_lib
        if any(f.name == 'uuid' for f in modelo._meta.concrete_fields) and 'uuid' in valores:
            campo_uuid = modelo._meta.get_field('uuid')
            em_uso = valores['uuid'] and modelo.objects.filter(uuid=valores['uuid']).exists()
            if em_uso or (not valores['uuid'] and not campo_uuid.null):
                valores['uuid'] = uuid_lib.uuid4()     # UUID já usado por outro registro: um novo
        obj = modelo(**valores)
        # Campos únicos que podem já estar em uso por outro registro
        if rotulo == 'academico.Turma':
            if not obj.codigo_convite or modelo.objects.filter(codigo_convite=obj.codigo_convite).exists():
                from academico.models import gerar_codigo_convite
                obj.codigo_convite = gerar_codigo_convite()
        if rotulo == 'academico.Disciplina' and modelo.objects.filter(codigo=obj.codigo).exists():
            obj.codigo = ''                     # o save() gera um código novo
            obj.save()
            return self._datas(modelo, obj, valores)
        if rotulo == 'questoes.Questao' and modelo.objects.filter(identificador=obj.identificador).exists():
            obj.identificador = ''
            obj.save()
            return self._datas(modelo, obj, valores)
        if rotulo == 'academico.Tutorial' and obj.slug and modelo.objects.filter(slug=obj.slug).exists():
            base, n = obj.slug[:40], 2
            while modelo.objects.filter(slug=f"{base}-{n}").exists():
                n += 1
            obj.slug = f"{base}-{n}"
        if rotulo == 'questoes.Questionario' and obj.token_link and modelo.objects.filter(token_link=obj.token_link).exists():
            obj.gerar_token_link()
        if rotulo == 'registro_notas.RegistroNotas':
            # Um registro por disciplina + turma: se já existe, as atividades/notas do backup vão para ele
            existente = modelo.objects.filter(disciplina_id=obj.disciplina_id, turma_id=obj.turma_id).first()
            if existente:
                return existente
        if rotulo == 'academico.Aula' and modelo.objects.filter(disciplina_id=obj.disciplina_id, ordem=obj.ordem).exists():
            ultima = modelo.objects.filter(disciplina_id=obj.disciplina_id).aggregate(m=models.Max('ordem'))['m'] or 0
            obj.ordem = ultima + 1
        # bulk_create: não chama save() (que reordena aulas, gera códigos etc.): grava o que veio do backup
        modelo.objects.bulk_create([obj])
        if obj.pk is None:
            obj = modelo.objects.get(uuid=obj.uuid) if hasattr(obj, 'uuid') and obj.uuid else modelo.objects.latest('pk')
        return self._datas(modelo, obj, valores)

    @staticmethod
    def _datas(modelo, obj, valores):
        """auto_now/auto_now_add trocam as datas ao gravar: devolve as datas originais do backup."""
        datas = {f.attname: valores[f.attname] for f in modelo._meta.concrete_fields
                 if getattr(f, 'auto_now', False) or getattr(f, 'auto_now_add', False)
                 if valores.get(f.attname)}
        if datas:
            modelo.objects.filter(pk=obj.pk).update(**datas)
        return obj

    def _restaurar_aluno(self, modelo, d):
        nome_rel = MODELOS['academico.Aluno']['rotulo']
        campos = d['fields']
        user_pk = self.usuarios.get(campos.get('user'))
        if not user_pk:
            self.relatorio[nome_rel]['ignorados'] += 1
            return
        existente = modelo.objects.filter(user_id=user_pk).first()
        if existente:
            self.mapa['academico.Aluno'][d['pk']] = existente.pk
            self.relatorio[nome_rel]['existentes'] += 1
            # vínculos só com turmas recriadas agora
            self.pendencias_m2m.append((modelo, existente.pk, modelo._meta.get_field('turmas'), campos.get('turmas', []), False))
            return
        uuid_valor = campos.get('uuid')
        if uuid_valor and modelo.objects.filter(uuid=uuid_valor).exists():
            uuid_valor = None
        import uuid as uuid_lib
        novo = modelo.objects.create(user_id=user_pk, uuid=uuid_valor or uuid_lib.uuid4())
        self.mapa['academico.Aluno'][d['pk']] = novo.pk
        self.novos['academico.Aluno'].add(d['pk'])
        self.relatorio[nome_rel]['novos'] += 1
        self.pendencias_m2m.append((modelo, novo.pk, modelo._meta.get_field('turmas'), campos.get('turmas', []), True))

    # ---------- execução ----------
    def executar(self, simular):
        self._planejar_arquivos()
        try:
            with transaction.atomic():
                self._restaurar_usuarios()
                self._restaurar_objetos()
                if simular:
                    raise _Desfazer()
                self._gravar_arquivos()
        except _Desfazer:
            pass
        except Exception:
            for caminho in self.arquivos_gravados:      # desfaz os arquivos gravados
                try:
                    os.remove(caminho)
                except OSError:
                    pass
            raise
        return self.resultado()

    def resultado(self):
        linhas = [(nome, c) for nome, c in self.relatorio.items() if any(c.values())]
        return {
            'linhas': linhas,
            'total_novos': sum(c['novos'] for _, c in linhas),
            'total_existentes': sum(c['existentes'] for _, c in linhas),
            'total_ignorados': sum(c['ignorados'] for _, c in linhas),
            'contas_sem_senha': self.contas_sem_senha,
            'contas_ignoradas': self.contas_ignoradas,
            'arquivos': self.arquivos,
        }


def restaurar(professor, caminho_zip, simular=True):
    """Prévia (simular=True) ou restauração de fato. Levanta BackupInvalido."""
    manifesto, dados, z = ler_backup(caminho_zip)
    with z:
        resultado = Restauracao(professor, manifesto, dados, z).executar(simular)
    resultado['manifesto'] = manifesto
    return resultado


def _sha256_arquivo(caminho):
    h = hashlib.sha256()
    with open(caminho, 'rb') as f:
        while bloco := f.read(1024 * 1024):
            h.update(bloco)
    return h.hexdigest()


def _sha256_zip(z, nome):
    h = hashlib.sha256()
    with z.open(nome) as f:
        while bloco := f.read(1024 * 1024):
            h.update(bloco)
    return h.hexdigest()
