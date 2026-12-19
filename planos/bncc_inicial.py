# Path: planos/bncc_inicial.py
"""Lista inicial da BNCC carregada pela migração 0002 (o professor acrescenta o resto colando a lista).

Competências gerais: títulos oficiais com o texto resumido. Habilidades: código e texto da BNCC
(confira sempre no documento oficial: basenacionalcomum.mec.gov.br).
(codigo, tipo, etapa, componente, anos, descricao)
"""
COMPETENCIAS_GERAIS = [
    ('CG01', 'Conhecimento', 'Valorizar e utilizar os conhecimentos historicamente construídos sobre o mundo físico, social, cultural e digital para entender e explicar a realidade e colaborar para uma sociedade justa, democrática e inclusiva.'),
    ('CG02', 'Pensamento científico, crítico e criativo', 'Exercitar a curiosidade intelectual e recorrer à abordagem própria das ciências (investigação, reflexão, análise crítica, imaginação e criatividade) para investigar causas, formular e resolver problemas e criar soluções, inclusive tecnológicas.'),
    ('CG03', 'Repertório cultural', 'Valorizar e fruir as diversas manifestações artísticas e culturais, das locais às mundiais, e participar de práticas diversificadas da produção artístico-cultural.'),
    ('CG04', 'Comunicação', 'Utilizar diferentes linguagens (verbal, corporal, visual, sonora e digital), além das linguagens artística, matemática e científica, para se expressar, partilhar informações e produzir sentidos que levem ao entendimento mútuo.'),
    ('CG05', 'Cultura digital', 'Compreender, utilizar e criar tecnologias digitais de informação e comunicação de forma crítica, significativa, reflexiva e ética nas diversas práticas sociais, incluindo as escolares, para comunicar, acessar e disseminar informações, produzir conhecimentos, resolver problemas e exercer protagonismo e autoria.'),
    ('CG06', 'Trabalho e projeto de vida', 'Valorizar a diversidade de saberes e vivências culturais e apropriar-se de conhecimentos e experiências que possibilitem entender as relações do mundo do trabalho e fazer escolhas alinhadas ao seu projeto de vida, com liberdade, autonomia, consciência crítica e responsabilidade.'),
    ('CG07', 'Argumentação', 'Argumentar com base em fatos, dados e informações confiáveis para formular, negociar e defender ideias, pontos de vista e decisões comuns que respeitem e promovam os direitos humanos, a consciência socioambiental e o consumo responsável.'),
    ('CG08', 'Autoconhecimento e autocuidado', 'Conhecer-se, apreciar-se e cuidar de sua saúde física e emocional, compreendendo-se na diversidade humana e reconhecendo suas emoções e as dos outros, com autocrítica e capacidade para lidar com elas.'),
    ('CG09', 'Empatia e cooperação', 'Exercitar a empatia, o diálogo, a resolução de conflitos e a cooperação, fazendo-se respeitar e promovendo o respeito ao outro e aos direitos humanos, com acolhimento e valorização da diversidade, sem preconceitos de qualquer natureza.'),
    ('CG10', 'Responsabilidade e cidadania', 'Agir pessoal e coletivamente com autonomia, responsabilidade, flexibilidade, resiliência e determinação, tomando decisões com base em princípios éticos, democráticos, inclusivos, sustentáveis e solidários.'),
]

HABILIDADES = [
    ('EM13LGG701', 'EM', 'Linguagens e suas Tecnologias', '1ª a 3ª série',
     'Explorar tecnologias digitais da informação e comunicação (TDIC), compreendendo seus princípios e funcionalidades, e utilizá-las de modo ético, criativo, responsável e adequado a práticas de linguagem em diferentes contextos.'),
    ('EM13LGG703', 'EM', 'Linguagens e suas Tecnologias', '1ª a 3ª série',
     'Utilizar diferentes linguagens, mídias e ferramentas digitais em processos de produção coletiva, colaborativa e projetos autorais em ambientes digitais.'),
    ('EM13LGG704', 'EM', 'Linguagens e suas Tecnologias', '1ª a 3ª série',
     'Apropriar-se criticamente de processos de pesquisa e busca de informação, por meio de ferramentas e dos novos formatos de produção e distribuição do conhecimento na cultura de rede.'),
    ('EM13MAT315', 'EM', 'Matemática e suas Tecnologias', '1ª a 3ª série',
     'Investigar e registrar, por meio de um fluxograma, quando possível, um algoritmo que resolve um problema.'),
    ('EM13MAT405', 'EM', 'Matemática e suas Tecnologias', '1ª a 3ª série',
     'Utilizar conceitos iniciais de uma linguagem de programação na implementação de algoritmos escritos em linguagem corrente e/ou matemática.'),
    ('EM13CHS106', 'EM', 'Ciências Humanas e Sociais Aplicadas', '1ª a 3ª série',
     'Utilizar as linguagens cartográfica, gráfica e iconográfica, diferentes gêneros textuais e tecnologias digitais de informação e comunicação de forma crítica, significativa, reflexiva e ética nas diversas práticas sociais, incluindo as escolares, para se comunicar, acessar e difundir informações, produzir conhecimentos, resolver problemas e exercer protagonismo e autoria na vida pessoal e coletiva.'),
    ('EF06MA01', 'EF', 'Matemática', '6º ano',
     'Comparar, ordenar, ler e escrever números naturais e números racionais cuja representação decimal é finita, fazendo uso da reta numérica.'),
    ('EF07MA05', 'EF', 'Matemática', '7º ano', 'Resolver um mesmo problema utilizando diferentes algoritmos.'),
    ('EF15LP03', 'EF', 'Língua Portuguesa', '1º ao 5º ano', 'Localizar informações explícitas em textos.'),
    ('EF35LP03', 'EF', 'Língua Portuguesa', '3º ao 5º ano', 'Identificar a ideia central do texto, demonstrando compreensão global.'),
]


def registros():
    for codigo, titulo, texto in COMPETENCIAS_GERAIS:
        yield {'codigo': codigo, 'tipo': 'COMPETENCIA', 'etapa': '', 'componente': titulo, 'anos': '',
               'descricao': f'{titulo}: {texto}'}
    for codigo, etapa, componente, anos, texto in HABILIDADES:
        yield {'codigo': codigo, 'tipo': 'HABILIDADE', 'etapa': etapa, 'componente': componente, 'anos': anos,
               'descricao': texto}
