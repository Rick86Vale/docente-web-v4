# Path: planos/assistente.py
"""Assistente de planejamento: rascunho do plano de aula a partir do tema, duração, metodologia e BNCC.

O projeto não tem um serviço de IA configurado; por isso há dois caminhos que funcionam sem chave:
1) gerar_local: estrutura completa montada aqui (etapas com tempo, objetivos, atividades, slides, avaliação);
2) prompt + ler_resposta: um prompt pronto para qualquer IA externa (ChatGPT, Claude, Gemini...) e a
   leitura da resposta em JSON, que preenche o plano do mesmo jeito.
"""
import json
import re
from collections import Counter

# Proporção do tempo de cada etapa do roteiro padrão
PROPORCOES = [('ACOLHIMENTO', .15), ('EXPLICACAO', .30), ('PRATICA', .40), ('ENCERRAMENTO', .15)]

METODOLOGIAS = {
    'EXPOSITIVA': {
        'nome': 'Aula expositiva dialogada',
        'ACOLHIMENTO': 'Pergunta disparadora sobre {tema} e registro, no quadro, do que a turma já sabe.',
        'EXPLICACAO': 'Exposição do conceito de {tema} com exemplos do cotidiano, intercalando perguntas à turma a cada novo tópico.',
        'PRATICA': 'Exercícios guiados sobre {tema}, primeiro resolvidos juntos e depois em duplas.',
        'ENCERRAMENTO': 'Síntese coletiva: cada dupla diz uma ideia-chave de {tema}; o professor fecha com um mapa no quadro.',
    },
    'INVERTIDA': {
        'nome': 'Sala de aula invertida',
        'ACOLHIMENTO': 'Retomada do material estudado em casa sobre {tema}: enquete rápida para ver o que ficou claro e o que gerou dúvida.',
        'EXPLICACAO': 'Esclarecimento das dúvidas levantadas na enquete, aprofundando os pontos de {tema} com mais erros.',
        'PRATICA': 'Resolução, em grupos, de problemas de aplicação de {tema}, com o professor circulando como mediador.',
        'ENCERRAMENTO': 'Cada grupo apresenta uma solução em 1 minuto; orientação do material para a próxima aula.',
    },
    'PROBLEMAS': {
        'nome': 'Aprendizagem baseada em problemas',
        'ACOLHIMENTO': 'Apresentação de um problema real ligado a {tema} e levantamento das hipóteses da turma.',
        'EXPLICACAO': 'Construção, com a turma, dos conceitos de {tema} necessários para resolver o problema.',
        'PRATICA': 'Grupos investigam e propõem uma solução para o problema, registrando o caminho seguido.',
        'ENCERRAMENTO': 'Comparação das soluções dos grupos e sistematização do que se aprendeu sobre {tema}.',
    },
    'PROJETOS': {
        'nome': 'Aprendizagem baseada em projetos',
        'ACOLHIMENTO': 'Apresentação do desafio do projeto envolvendo {tema} e formação das equipes.',
        'EXPLICACAO': 'Mini-aula com os conceitos de {tema} que o projeto exige e combinação dos entregáveis.',
        'PRATICA': 'Equipes trabalham na etapa do projeto do dia, com checklist de entregas.',
        'ENCERRAMENTO': 'Diário de bordo: cada equipe registra o que avançou, o que travou e o próximo passo.',
    },
    'ESTACOES': {
        'nome': 'Rotação por estações',
        'ACOLHIMENTO': 'Explicação das estações e da rotação; divisão da turma em grupos.',
        'EXPLICACAO': 'Estação 1 (com o professor): explicação curta de {tema} com exemplos.',
        'PRATICA': 'Estações 2 e 3: exercício individual de {tema} e atividade em grupo/digital, com rodízio cronometrado.',
        'ENCERRAMENTO': 'Roda de conversa: o que cada estação ensinou sobre {tema}; bilhete de saída.',
    },
    'PARES': {
        'nome': 'Instrução por pares',
        'ACOLHIMENTO': 'Pergunta conceitual sobre {tema} respondida individualmente (cartões ou votação).',
        'EXPLICACAO': 'Explicação curta de {tema}, seguida de nova pergunta conceitual.',
        'PRATICA': 'Os alunos discutem as respostas em pares e votam de novo; o professor explica a resposta certa.',
        'ENCERRAMENTO': 'Revisão das perguntas com mais erros e síntese de {tema}.',
    },
    'GAMIFICACAO': {
        'nome': 'Gamificação',
        'ACOLHIMENTO': 'Apresentação do desafio/jogo da aula sobre {tema}, regras e pontuação.',
        'EXPLICACAO': 'Explicação de {tema} em fases, com perguntas rápidas que valem pontos.',
        'PRATICA': 'Competição em equipes (quiz ao vivo ou desafios) aplicando {tema}.',
        'ENCERRAMENTO': 'Placar final, comentário das questões mais erradas e reconhecimento das equipes.',
    },
    'MAO_NA_MASSA': {
        'nome': 'Atividade prática / mão na massa',
        'ACOLHIMENTO': 'Demonstração curta do que será construído/experimentado sobre {tema}.',
        'EXPLICACAO': 'Passo a passo de {tema}, mostrando o procedimento e os cuidados.',
        'PRATICA': 'Os alunos executam a prática de {tema} em duplas, com roteiro e pontos de verificação.',
        'ENCERRAMENTO': 'Socialização dos resultados, problemas encontrados e como foram resolvidos.',
    },
}
TITULOS_ETAPA = {
    'ACOLHIMENTO': 'Acolhimento e conhecimentos prévios',
    'EXPLICACAO': 'Explicação e construção do conceito',
    'PRATICA': 'Atividade prática',
    'ENCERRAMENTO': 'Encerramento e síntese',
}
PALAVRAS_VAZIAS = set('''a o e é de da do das dos em no na nos nas um uma uns umas para por com sem que se ao aos à às
como mais mas ou ser são foi pelo pela pelos pelas sua seu suas seus este esta isso isto essa esse entre sobre também
quando onde muito pode podem cada outro outra the and of to in is for on with this that'''.split())


def _arredondar(minutos):
    return max(5, int(round(minutos / 5.0)) * 5)


def distribuir(total):
    """Minutos de cada etapa somando exatamente `total`."""
    total = max(10, int(total or 50))
    partes = [_arredondar(total * p) for _, p in PROPORCOES]
    partes[2] += total - sum(partes)          # o ajuste fica na atividade prática
    if partes[2] < 5:
        partes = [total // 4] * 3 + [total - 3 * (total // 4)]
    return partes


def conceitos_chave(texto, limite=6):
    palavras = re.findall(r'[A-Za-zÀ-ÿ]{4,}', (texto or '').lower())
    contagem = Counter(p for p in palavras if p not in PALAVRAS_VAZIAS)
    return [p for p, _ in contagem.most_common(limite)]


def gerar_local(tema, duracao_total, metodologia='', habilidades=(), ano_serie='', texto_apoio=''):
    """Rascunho completo sem IA externa. habilidades: objetos HabilidadeBNCC (ou dicts com codigo/descricao)."""
    tema = (tema or 'o tema da aula').strip()
    met = METODOLOGIAS.get(metodologia) or METODOLOGIAS['EXPOSITIVA']
    minutos = distribuir(duracao_total)
    chaves = conceitos_chave(texto_apoio)
    extra = f' Conceitos do material de apoio: {", ".join(chaves)}.' if chaves else ''
    etapas = []
    for (tipo, _), m in zip(PROPORCOES, minutos):
        descricao = met[tipo].format(tema=tema)
        if tipo == 'EXPLICACAO':
            descricao += extra
        etapas.append({'tipo': tipo, 'titulo': TITULOS_ETAPA[tipo], 'minutos': m, 'descricao': descricao})

    publico = f' ({ano_serie})' if ano_serie else ''
    objetivos = [
        f'Compreender os conceitos fundamentais de {tema}.',
        f'Aplicar {tema} na resolução de situações-problema{publico}.',
        f'Analisar e explicar, com as próprias palavras, exemplos de {tema}.',
    ]
    for h in list(habilidades)[:3]:
        codigo = getattr(h, 'codigo', None) or (h.get('codigo') if isinstance(h, dict) else '')
        if codigo and not codigo.startswith('CG'):
            objetivos.append(f'Desenvolver a habilidade {codigo} da BNCC no contexto de {tema}.')

    atividades = [
        f'Questões de verificação rápida sobre {tema} (múltipla escolha ou verdadeiro/falso).',
        f'Situação-problema contextualizada em que os alunos aplicam {tema} e justificam a resposta.',
        f'Desafio em duplas: criar um exemplo próprio de {tema} e trocar com outra dupla para resolver.',
        f'Bilhete de saída: "O que aprendi hoje sobre {tema}" e "Qual dúvida ainda tenho".',
    ]
    slides = [
        f'{tema}: título e pergunta disparadora',
        'O que já sabemos? (conhecimentos prévios)',
        f'Conceito principal de {tema}',
        'Exemplos do cotidiano',
        'Passo a passo / como resolver',
        'Atividade prática: instruções',
        'Síntese: ideias-chave da aula',
    ] + [f'Conceito: {c}' for c in chaves[:3]]
    return {
        'objetivos': objetivos,
        'etapas': etapas,
        'atividades': atividades,
        'slides': slides,
        'avaliacao_criterios': [
            f'Explica com clareza os conceitos de {tema}.',
            'Aplica o conteúdo corretamente na atividade prática.',
            'Participa das discussões e colabora com os colegas.',
        ],
        'avaliacao_instrumentos': ['Observação durante a atividade prática', 'Exercícios entregues', 'Bilhete de saída'],
        'recursos': [
            {'tipo': 'SLIDES', 'titulo': f'Slides: {tema}'},
            {'tipo': 'EXERCICIO', 'titulo': f'Lista de exercícios: {tema}'},
        ],
        'metodologia': metodologia if metodologia in METODOLOGIAS else 'EXPOSITIVA',
        'origem': 'local',
    }


def prompt(tema, duracao_total, metodologia='', habilidades=(), ano_serie='', disciplina='', texto_apoio=''):
    """Prompt pronto para uma IA externa; pede só o JSON no formato que o sistema lê."""
    met = METODOLOGIAS.get(metodologia, {}).get('nome', 'a metodologia ativa mais adequada')
    linhas_bncc = '\n'.join(f'- {h.codigo}: {h.descricao}' for h in habilidades) or '- (nenhuma escolhida: sugira a mais adequada)'
    apoio = f'\n\nMaterial de apoio enviado pelo professor (use como base):\n"""\n{texto_apoio[:6000]}\n"""' if texto_apoio else ''
    return f'''Você é um coordenador pedagógico experiente. Elabore um plano de aula em português do Brasil.

Disciplina: {disciplina or "(não informada)"}
Tema: {tema}
Ano/série: {ano_serie or "(não informado)"}
Duração total: {duracao_total} minutos
Metodologia: {met}
Habilidades/competências da BNCC:
{linhas_bncc}{apoio}

Responda SOMENTE com um JSON válido, sem texto antes ou depois, neste formato:
{{
  "objetivos": ["o que o aluno deve compreender, analisar ou conseguir fazer ao final", "..."],
  "etapas": [
    {{"tipo": "ACOLHIMENTO", "titulo": "...", "minutos": 10, "descricao": "o que o professor e os alunos fazem"}},
    {{"tipo": "EXPLICACAO", "titulo": "...", "minutos": 15, "descricao": "..."}},
    {{"tipo": "PRATICA", "titulo": "...", "minutos": 20, "descricao": "..."}},
    {{"tipo": "ENCERRAMENTO", "titulo": "...", "minutos": 5, "descricao": "..."}}
  ],
  "atividades": ["atividade ou exercício", "..."],
  "slides": ["tópico do slide 1", "..."],
  "avaliacao_criterios": ["critério", "..."],
  "avaliacao_instrumentos": ["instrumento", "..."],
  "recursos": [{{"tipo": "SLIDES", "titulo": "...", "url": ""}}]
}}
Regras: a soma dos minutos das etapas deve ser {duracao_total}; "tipo" de etapa é ACOLHIMENTO, EXPLICACAO,
PRATICA, ENCERRAMENTO, AVALIACAO ou OUTRA; "tipo" de recurso é SLIDES, VIDEO, TEXTO, EXERCICIO, LINK ou OUTRO.'''


def _lista(valor, limite=20):
    if isinstance(valor, str):
        valor = [l for l in valor.splitlines()]
    if not isinstance(valor, list):
        return []
    return [str(v).strip()[:500] for v in valor if str(v).strip()][:limite]


def ler_resposta(texto):
    """Lê o JSON devolvido pela IA externa (aceita cercas ```json). ValueError com mensagem clara se não der."""
    texto = (texto or '').strip()
    if not texto:
        raise ValueError('Cole a resposta da IA.')
    cerca = re.search(r'```(?:json)?\s*(\{.*\})\s*```', texto, re.S)
    if cerca:
        texto = cerca.group(1)
    else:
        ini, fim = texto.find('{'), texto.rfind('}')
        if ini < 0 or fim <= ini:
            raise ValueError('A resposta não tem um JSON (o trecho entre { e }).')
        texto = texto[ini:fim + 1]
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as erro:
        raise ValueError(f'O JSON da resposta está incompleto ou com erro (linha {erro.lineno}).') from None
    if not isinstance(dados, dict):
        raise ValueError('O JSON precisa ser um objeto { ... }.')
    from .models import EtapaPlano, RecursoPlano
    tipos_etapa = {t for t, _ in EtapaPlano.TIPOS}
    tipos_recurso = {t for t, _ in RecursoPlano.TIPOS}
    etapas = []
    for e in dados.get('etapas') or []:
        if not isinstance(e, dict):
            continue
        try:
            minutos = max(1, min(600, int(float(e.get('minutos') or 10))))
        except (TypeError, ValueError):
            minutos = 10
        tipo = str(e.get('tipo') or 'OUTRA').upper()
        etapas.append({'tipo': tipo if tipo in tipos_etapa else 'OUTRA',
                       'titulo': (str(e.get('titulo') or TITULOS_ETAPA.get(tipo, 'Etapa')).strip() or 'Etapa')[:150],
                       'minutos': minutos, 'descricao': str(e.get('descricao') or '').strip()[:4000]})
    recursos = []
    for r in dados.get('recursos') or []:
        if isinstance(r, str):
            r = {'titulo': r}
        if not isinstance(r, dict) or not str(r.get('titulo') or '').strip():
            continue
        tipo = str(r.get('tipo') or 'OUTRO').upper()
        url = str(r.get('url') or '').strip()
        recursos.append({'tipo': tipo if tipo in tipos_recurso else 'OUTRO', 'titulo': str(r['titulo']).strip()[:200],
                         'url': url if url.startswith(('http://', 'https://')) else ''})
    saida = {
        'objetivos': _lista(dados.get('objetivos')), 'etapas': etapas[:20], 'atividades': _lista(dados.get('atividades')),
        'slides': _lista(dados.get('slides'), 40), 'avaliacao_criterios': _lista(dados.get('avaliacao_criterios')),
        'avaliacao_instrumentos': _lista(dados.get('avaliacao_instrumentos')), 'recursos': recursos[:20], 'origem': 'externa',
    }
    if not saida['etapas'] and not saida['objetivos']:
        raise ValueError('A resposta não trouxe etapas nem objetivos.')
    return saida


def aplicar(plano, dados, substituir_etapas=True):
    """Preenche o plano com o rascunho (local ou da IA externa) e salva."""
    from .models import EtapaPlano, RecursoPlano
    juntar = '\n'.join
    if dados.get('objetivos'):
        plano.objetivos = juntar(dados['objetivos'])
    if dados.get('atividades'):
        plano.atividades_sugeridas = juntar(dados['atividades'])
    if dados.get('slides'):
        plano.topicos_slides = juntar(dados['slides'])
    if dados.get('avaliacao_criterios'):
        plano.avaliacao_criterios = juntar(dados['avaliacao_criterios'])
    if dados.get('avaliacao_instrumentos'):
        plano.avaliacao_instrumentos = juntar(dados['avaliacao_instrumentos'])
    if dados.get('metodologia') and not plano.metodologia:
        plano.metodologia = dados['metodologia']
    plano.save()
    if dados.get('etapas'):
        if substituir_etapas:
            plano.etapas.all().delete()
        base = plano.etapas.count()
        EtapaPlano.objects.bulk_create([
            EtapaPlano(plano=plano, ordem=base + i + 1, tipo=e['tipo'], titulo=e['titulo'], minutos=e['minutos'],
                       descricao=e.get('descricao', '')) for i, e in enumerate(dados['etapas'])])
    if dados.get('recursos'):
        existentes = {t.lower() for t in plano.recursos.values_list('titulo', flat=True)}
        base = plano.recursos.count()
        novos = [r for r in dados['recursos'] if r['titulo'].lower() not in existentes]
        RecursoPlano.objects.bulk_create([
            RecursoPlano(plano=plano, ordem=base + i + 1, tipo=r['tipo'], titulo=r['titulo'], url=r.get('url', ''))
            for i, r in enumerate(novos)])
    return plano
