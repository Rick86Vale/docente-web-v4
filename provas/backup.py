"""Backup de prova (arquivo JSON): gerado sempre que uma prova é excluída, e importável depois.

O arquivo guarda a prova inteira: configuração e cabeçalho, disciplinas, banco de questões escolhido,
versões com os itens (ordem das alternativas e letra correta, ou seja, o gabarito) e as folhas corrigidas.
Cada item leva também uma cópia da questão (enunciado e alternativas), para consulta.

Na restauração, tudo é revalidado e só se liga ao que é do professor que importa:
- questões e alternativas: só as dele que ainda existem; senão o item fica só com o identificador e a letra
  correta (o gabarito continua valendo para a correção);
- disciplinas: só as dele;
- códigos e UUIDs: os originais, se estiverem livres (as folhas já impressas continuam batendo com a versão);
  se já estiverem em uso, a prova recebe códigos novos.
"""
import json
import uuid as uuid_lib
from decimal import Decimal, InvalidOperation

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.html import strip_tags

from academico.models import Disciplina
from questoes.models import Alternativa, Questao

from .models import CorrecaoFolha, ItemVersao, Prova, VersaoProva

FORMATO = 'docente-web/prova'
VERSAO = 1
LIMITE_BYTES = 10 * 1024 * 1024
MAX_VERSOES, MAX_ITENS, MAX_FOLHAS = 50, 300, 5000

# Campos simples da prova que vão no arquivo (o resto é relação, chave ou data automática)
CAMPOS_PROVA = ('titulo', 'instrucoes', 'instituicao', 'curso', 'disciplina_cabecalho', 'professor_nome', 'turma',
                'data_aplicacao', 'tipo_prova', 'ordem_banco', 'modo_quantidade', 'total_questoes', 'questoes_diferentes',
                'num_versoes', 'modo_variacao', 'embaralhar_questoes', 'embaralhar_alternativas', 'com_folha_resposta',
                'linhas_padrao', 'linhas_questoes', 'semente')


class ErroBackup(Exception):
    """Arquivo que não é um backup de prova válido (mensagem pronta para o professor)."""


# ----------------------------------------------------------------------------------- gerar
def _questao(q):
    if q is None:
        return None
    return {'id': q.pk, 'identificador': q.identificador, 'tipo': q.tipo,
            'enunciado': strip_tags(q.enunciado or '').strip()[:4000],
            'alternativas': [{'id': a.pk, 'texto': strip_tags(a.texto or '').strip()[:1000], 'correta': a.correta}
                             for a in sorted(q.alternativas.all(), key=lambda a: a.pk)]}


def gerar(prova):
    """Dicionário serializável com a prova inteira."""
    versoes = (prova.versoes.prefetch_related('itens__questao__alternativas', 'correcoes').order_by('numero'))
    dados = {
        'formato': FORMATO, 'versao': VERSAO, 'gerado_em': timezone.now(),
        'prova': {
            'uuid': prova.uuid, 'codigo': prova.codigo, 'criada_em': prova.criada_em,
            **{c: getattr(prova, c) for c in CAMPOS_PROVA},
            'disciplinas': [{'id': d.pk, 'nome': d.nome} for d in prova.disciplinas.all()],
            'questoes_banco': list(prova.questoes.values_list('pk', flat=True)),
        },
        'versoes': [{
            'uuid': v.uuid, 'numero': v.numero, 'codigo': v.codigo, 'semente': v.semente,
            'itens': [{'posicao': i.posicao, 'questao_id': i.questao_id, 'identificador_questao': i.identificador_questao,
                       'comum': i.comum, 'ordem_alternativas': i.ordem_alternativas, 'letra_correta': i.letra_correta,
                       'questao': _questao(i.questao)} for i in v.itens.all()],
            'correcoes': [{'aluno': c.aluno, 'matricula': c.matricula, 'marcacoes': c.marcacoes, 'acertos': c.acertos,
                           'erros': c.erros, 'brancos': c.brancos, 'anuladas': c.anuladas, 'nota': c.nota,
                           'nota_maxima': c.nota_maxima, 'ajustes_manuais': c.ajustes_manuais, 'origem': c.origem,
                           'criada_em': c.criada_em} for c in v.correcoes.all()],
        } for v in versoes],
    }
    # Normaliza (datas, UUIDs e decimais viram texto), para gravar no banco igual ao arquivo
    return json.loads(json.dumps(dados, cls=DjangoJSONEncoder))


def para_arquivo(dados):
    return json.dumps(dados, ensure_ascii=False, indent=1)


def nome_arquivo(codigo, quando=None):
    quando = timezone.localtime(quando or timezone.now())
    return f"backup-prova-{codigo}-{quando:%Y%m%d-%H%M}.json"


def resumo(dados):
    versoes = dados.get('versoes') or []
    return {'versoes': len(versoes), 'folhas': sum(len(v.get('correcoes') or []) for v in versoes),
            'questoes': len(versoes[0].get('itens') or []) if versoes else 0}


# ----------------------------------------------------------------------------------- ler
def ler_arquivo(arquivo):
    """Arquivo enviado (UploadedFile) -> dicionário validado no formato. Levanta ErroBackup."""
    if arquivo.size > LIMITE_BYTES:
        raise ErroBackup('Arquivo grande demais (máximo de 10 MB).')
    try:
        dados = json.loads(arquivo.read().decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        raise ErroBackup('Este arquivo não é um backup de prova do Docente Web (JSON inválido).')
    validar(dados)
    return dados


def validar(dados):
    if not isinstance(dados, dict) or dados.get('formato') != FORMATO:
        raise ErroBackup('Este arquivo não é um backup de prova do Docente Web.')
    if not isinstance(dados.get('versao'), int) or dados['versao'] > VERSAO:
        raise ErroBackup('Backup gerado por uma versão mais nova do sistema: atualize o Docente Web para importá-lo.')
    prova, versoes = dados.get('prova'), dados.get('versoes')
    if not isinstance(prova, dict) or not isinstance(versoes, list):
        raise ErroBackup('Backup incompleto: faltam os dados da prova ou das versões.')
    if not str(prova.get('titulo') or '').strip():
        raise ErroBackup('Backup incompleto: a prova não tem título.')
    if len(versoes) > MAX_VERSOES or any(not isinstance(v, dict) for v in versoes):
        raise ErroBackup('Backup com versões inválidas.')
    for v in versoes:
        if not isinstance(v.get('itens', []), list) or not isinstance(v.get('correcoes', []), list):
            raise ErroBackup('Backup com versões inválidas.')
        if len(v.get('itens', [])) > MAX_ITENS or len(v.get('correcoes', [])) > MAX_FOLHAS:
            raise ErroBackup('Backup grande demais para importar.')


# ----------------------------------------------------------------------------------- restaurar
def _int(valor, padrao=0, minimo=0, maximo=10 ** 9):
    try:
        return max(minimo, min(maximo, int(valor)))
    except (TypeError, ValueError):
        return padrao


def _dec(valor, padrao='0'):
    try:
        d = Decimal(str(valor))
        return d if d.is_finite() and abs(d) < 10000 else Decimal(padrao)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(padrao)


def _uuid_livre(valor, modelo):
    try:
        u = uuid_lib.UUID(str(valor))
    except (ValueError, TypeError, AttributeError):
        return None
    return None if modelo.objects.filter(uuid=u).exists() else u


def _campo_prova(nome, valor):
    campo = Prova._meta.get_field(nome)
    if nome == 'data_aplicacao':
        return parse_date(valor) if isinstance(valor, str) else None
    if nome in ('ordem_banco', 'linhas_questoes'):
        return valor if isinstance(valor, (list, dict)) else campo.get_default()
    if campo.get_internal_type() == 'BooleanField':
        return bool(valor)
    if campo.get_internal_type().startswith('Positive') or campo.get_internal_type().endswith('IntegerField'):
        return _int(valor, campo.get_default(), 0, 10 ** 15 if nome == 'semente' else 1000)
    texto = '' if valor is None else str(valor)
    if campo.choices:
        return texto if texto in dict(campo.choices) else campo.get_default()
    return texto[:campo.max_length] if campo.max_length else texto


def _letras(m):
    return ''.join(sorted({c for c in str(m or '').upper() if c in 'ABCDE'}))


@transaction.atomic
def restaurar(dados, professor):
    """Cria a prova do backup para o professor. Devolve (prova, avisos)."""
    validar(dados)
    p = dados['prova']
    avisos = []
    prova = Prova(criador=professor, **{c: _campo_prova(c, p.get(c)) for c in CAMPOS_PROVA if c in p})
    if not prova.titulo.strip():
        raise ErroBackup('Backup incompleto: a prova não tem título.')
    codigo = str(p.get('codigo') or '').strip().upper()
    if codigo and len(codigo) <= 20 and codigo.isalnum() and not Prova.objects.filter(codigo=codigo).exists():
        prova.codigo = codigo
    elif codigo:
        avisos.append(f'O código {codigo[:20]} já está em uso: a prova recebeu o código novo e as folhas impressas '
                      'antes não serão reconhecidas pelo QR Code (corrija em lote escolhendo a versão).')
    u = _uuid_livre(p.get('uuid'), Prova)
    if u:
        prova.uuid = u
    prova.save()

    # Disciplinas e banco de questões: só o que é do professor
    ids_disc = [_int(d.get('id'), -1) for d in p.get('disciplinas') or [] if isinstance(d, dict)]
    disciplinas = list(Disciplina.objects.filter(pk__in=ids_disc, professor=professor))
    prova.disciplinas.set(disciplinas)
    if len(disciplinas) < len(ids_disc):
        avisos.append(f'{len(ids_disc) - len(disciplinas)} disciplina(s) da prova não existem mais na sua conta.')
    ids_banco = [_int(i, -1) for i in p.get('questoes_banco') or []]
    prova.questoes.set(Questao.objects.filter(pk__in=ids_banco, criador=professor))

    ids_itens = {_int(i.get('questao_id'), -1) for v in dados['versoes'] for i in v.get('itens', []) if isinstance(i, dict)}
    questoes = {q.pk: q for q in Questao.objects.filter(pk__in=ids_itens, criador=professor)}
    alternativas = {}
    for a_pk, q_pk in Alternativa.objects.filter(questao_id__in=questoes).values_list('pk', 'questao_id'):
        alternativas.setdefault(q_pk, set()).add(a_pk)

    faltando, n_folhas = set(), 0
    numeros = set()
    for v in dados['versoes']:
        numero = _int(v.get('numero'), 0, 1, 99)
        if numero in numeros:
            continue
        numeros.add(numero)
        versao = VersaoProva(prova=prova, numero=numero, semente=_int(v.get('semente'), 0, 0, 10 ** 15))
        u = _uuid_livre(v.get('uuid'), VersaoProva)
        if u:
            versao.uuid = u
        versao.save()
        posicoes = set()
        for i in v.get('itens', []):
            if not isinstance(i, dict):
                continue
            posicao = _int(i.get('posicao'), 0, 1, 1000)
            if posicao in posicoes:
                continue
            posicoes.add(posicao)
            q = questoes.get(_int(i.get('questao_id'), -1))
            if q is None and i.get('questao_id'):
                faltando.add(i.get('questao_id'))
            ordem = [a for a in (i.get('ordem_alternativas') or []) if isinstance(a, int)]
            ordem = [a for a in ordem if a in alternativas.get(q.pk, set())] if q else []
            ItemVersao.objects.create(
                versao=versao, posicao=posicao, questao=q, comum=bool(i.get('comum', True)), ordem_alternativas=ordem,
                identificador_questao=str(i.get('identificador_questao') or '')[:20],
                letra_correta=str(i.get('letra_correta') or '')[:20])
        for c in v.get('correcoes', []):
            if not isinstance(c, dict):
                continue
            marcacoes = [_letras(m) for m in (c.get('marcacoes') or [])][:1000] if isinstance(c.get('marcacoes'), list) else []
            folha = CorrecaoFolha.objects.create(
                versao=versao, professor=professor, aluno=str(c.get('aluno') or '')[:150],
                matricula=str(c.get('matricula') or '')[:40], marcacoes=marcacoes,
                acertos=_int(c.get('acertos'), 0, 0, 32000), erros=_int(c.get('erros'), 0, 0, 32000),
                brancos=_int(c.get('brancos'), 0, 0, 32000), anuladas=_int(c.get('anuladas'), 0, 0, 32000),
                nota=_dec(c.get('nota')), nota_maxima=_dec(c.get('nota_maxima'), '10'),
                ajustes_manuais=_int(c.get('ajustes_manuais'), 0, 0, 500),
                origem=c.get('origem') if c.get('origem') in dict(CorrecaoFolha.ORIGENS) else CorrecaoFolha.ORIGEM_CELULAR)
            quando = parse_datetime(c['criada_em']) if isinstance(c.get('criada_em'), str) else None
            if quando:   # mantém a data original da correção
                CorrecaoFolha.objects.filter(pk=folha.pk).update(criada_em=quando)
            n_folhas += 1
    quando = parse_datetime(p['criada_em']) if isinstance(p.get('criada_em'), str) else None
    if quando:
        Prova.objects.filter(pk=prova.pk).update(criada_em=quando)
    if faltando:
        avisos.append(f'{len(faltando)} questão(ões) não existem mais no seu banco: nesses itens ficou só o gabarito '
                      '(a correção funciona, mas a impressão da prova não mostra o enunciado).')
    if not numeros:
        avisos.append('O backup não tinha versões geradas: a prova voltou como rascunho.')
    return prova, avisos
