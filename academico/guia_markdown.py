"""
Conteúdo do Guia de Markdown (página fixa para professores).

Cada exemplo traz o texto em Markdown; a página mostra esse texto e, ao lado, o
resultado gerado pelo MESMO filtro usado nas aulas (templatetags.markdown_extras),
então o que aparece no guia é exatamente o que aparece na aula.
Só entram recursos que o filtro das aulas suporta (extensões extra, codehilite, nl2br).
"""

# Resumo rápido: (o que fazer, como escrever)
RESUMO = [
    ("Título de seção", "## Título"),
    ("Subtítulo", "### Subtítulo"),
    ("Negrito", "**texto**"),
    ("Itálico", "*texto*"),
    ("Código no meio do texto", "`código`"),
    ("Lista com marcadores", "- item"),
    ("Lista numerada", "1. item"),
    ("Link", "[texto](https://site.com)"),
    ("Imagem", "![descrição](endereço)"),
    ("Imagem em tamanho médio", "![…](…){: .media }"),
    ("Citação", "> texto"),
    ("Bloco de código", "```java … ```"),
    ("Linha separadora", "---"),
]

SECOES = [
    {
        "id": "titulos",
        "titulo": "Títulos",
        "icone": "fa-heading",
        "intro": "Use # no início da linha, seguido de um espaço. Quanto mais #, menor o título.",
        "exemplos": [
            {
                "codigo": "## 1. Introdução\n\n### 1.1 O que é um algoritmo\n\n#### Observação",
                "dica": "O título da aula já aparece no topo da página: comece as seções com ## e use ### para subdivisões. "
                        "Os títulos ## e ### viram os tópicos do sumário da apostila.",
            },
        ],
    },
    {
        "id": "paragrafos",
        "titulo": "Parágrafos e quebras de linha",
        "icone": "fa-paragraph",
        "intro": "Deixe uma linha em branco para começar um novo parágrafo. "
                 "Um Enter simples apenas quebra a linha dentro do mesmo parágrafo.",
        "exemplos": [
            {
                "codigo": "Primeira linha do parágrafo.\nSegunda linha (Enter simples).\n\nNovo parágrafo (linha em branco antes).",
            },
        ],
    },
    {
        "id": "enfase",
        "titulo": "Negrito, itálico e código no texto",
        "icone": "fa-bold",
        "intro": "Envolva o trecho com asteriscos ou crases.",
        "exemplos": [
            {
                "codigo": "Isto é **negrito**, isto é *itálico* e isto é ***os dois***.\n"
                          "O método `System.out.println()` escreve na tela.",
                "dica": "Para mostrar um asterisco de verdade, escreva \\* (barra invertida antes).",
            },
        ],
    },
    {
        "id": "listas",
        "titulo": "Listas",
        "icone": "fa-list-ul",
        "intro": "Comece cada item com - (ou *) para marcadores, ou com 1. para numerar. "
                 "Deixe uma linha em branco antes da lista.",
        "exemplos": [
            {
                "codigo": "Pilares da POO:\n\n- Encapsulamento\n- Herança\n    - Simples\n    - Múltipla (por interfaces)\n- Polimorfismo",
                "dica": "Para criar uma sublista, recue o item com 4 espaços.",
            },
            {
                "codigo": "1. Abra o terminal\n2. Compile o arquivo\n3. Execute o programa",
            },
        ],
    },
    {
        "id": "links",
        "titulo": "Links",
        "icone": "fa-link",
        "intro": "O texto visível vai entre colchetes e o endereço entre parênteses, sem espaço entre eles.",
        "exemplos": [
            {
                "codigo": "Consulte a [documentação oficial do Java](https://docs.oracle.com/en/java/).\n\n"
                          "Endereço direto: <https://www.python.org>",
            },
        ],
    },
    {
        "id": "imagens",
        "titulo": "Imagens",
        "icone": "fa-image",
        "intro": "Igual a um link, com ! na frente. O texto entre colchetes descreve a imagem (acessibilidade).",
        "exemplos": [
            {
                "codigo": "![Diagrama de classes](/static/img/guia-markdown-exemplo.svg)",
                "dica": "No editor de aula basta colar uma imagem com Ctrl+V: ela é enviada ao servidor e o "
                        "código ![Imagem](…) é inserido sozinho.",
            },
        ],
    },
    {
        "id": "tamanho-imagens",
        "titulo": "Tamanho das imagens",
        "icone": "fa-up-right-and-down-left-from-center",
        "intro": "Nenhuma imagem passa de 70% da largura do texto. Para deixá-la menor, escreva o tamanho entre "
                 "chaves logo depois da imagem, sem espaço: {: .pequena }, {: .media } ou {: .grande }.",
        "exemplos": [
            {
                "codigo": "![Diagrama de classes](/static/img/guia-markdown-exemplo.svg){: .pequena }",
                "dica": ".pequena ocupa 30% da largura do texto.",
            },
            {
                "codigo": "![Diagrama de classes](/static/img/guia-markdown-exemplo.svg){: .media }",
                "dica": ".media ocupa 50% da largura do texto.",
            },
            {
                "codigo": "![Diagrama de classes](/static/img/guia-markdown-exemplo.svg){: .grande }",
                "dica": ".grande ocupa 70%, o máximo permitido. Sem tamanho, a imagem aparece no tamanho original, "
                        "também limitada a 70%.",
            },
            {
                "codigo": '![Diagrama de classes](/static/img/guia-markdown-exemplo.svg){: style="width: 40%" }',
                "dica": "Precisa de outra medida? Use style=\"width: …%\". Valores acima de 70% são reduzidos ao limite.",
            },
        ],
        "rodape": "No editor de aula, os botões Pequena, Média, Grande e Original, acima do campo de texto, "
                  "fazem isso por você: coloque o cursor na linha da imagem e clique no tamanho. "
                  "No celular, as imagens ficam maiores automaticamente para continuarem legíveis.",
    },
    {
        "id": "codigo",
        "titulo": "Blocos de código",
        "icone": "fa-code",
        "intro": "Coloque o código entre duas linhas com três crases (```). Informe a linguagem logo após as "
                 "primeiras crases para colorir corretamente.",
        "exemplos": [
            {
                "codigo": "```java\npublic class Ola {\n    public static void main(String[] args) {\n"
                          "        System.out.println(\"Olá, turma!\");\n    }\n}\n```",
                "dica": "Linguagens comuns: java, python, html, css, javascript, sql, csharp, arduino, console. "
                        "Sem a linguagem, o sistema tenta adivinhar; para garantir, informe-a.",
            },
            {
                "codigo": "```python\nnotas = [7.5, 8.0, 9.2]\nmedia = sum(notas) / len(notas)\nprint(f\"Média: {media:.1f}\")\n```",
            },
        ],
    },
    {
        "id": "citacoes",
        "titulo": "Citações",
        "icone": "fa-quote-left",
        "intro": "Comece a linha com >.",
        "exemplos": [
            {
                "codigo": "> Programas devem ser escritos para pessoas lerem,\n> e só incidentalmente para máquinas executarem.\n>\n> — Harold Abelson",
            },
        ],
    },
    {
        "id": "tabelas",
        "titulo": "Tabelas",
        "icone": "fa-table",
        "intro": "Separe as colunas com | e coloque uma linha de traços abaixo do cabeçalho. "
                 "Os dois-pontos na linha de traços definem o alinhamento.",
        "exemplos": [
            {
                "codigo": "| Tipo | Tamanho | Exemplo |\n|:-----|:-------:|--------:|\n"
                          "| int | 32 bits | 42 |\n| double | 64 bits | 3.14 |\n| boolean | 1 bit | true |",
                "dica": ":--- alinha à esquerda, :---: centraliza e ---: alinha à direita.",
            },
        ],
    },
    {
        "id": "destaques",
        "titulo": "Caixas de destaque",
        "icone": "fa-square-check",
        "intro": "Recurso do Docente Web: caixas coloridas para dicas, sucessos, atenção e erros. "
                 "Mantenha markdown=\"1\" para poder usar Markdown dentro da caixa.",
        "exemplos": [
            {
                "codigo": '<div class="callout callout-info" markdown="1">\n**Dica:** use nomes de variáveis que expliquem o seu propósito.\n</div>\n\n'
                          '<div class="callout callout-success" markdown="1">\n**Pronto!** O programa compilou sem erros.\n</div>\n\n'
                          '<div class="callout callout-warning" markdown="1">\n**Atenção:** Java diferencia maiúsculas de minúsculas.\n</div>\n\n'
                          '<div class="callout callout-danger" markdown="1">\n**Erro comum:** esquecer o ponto e vírgula no fim da instrução.\n</div>',
                "dica": "Cores disponíveis: callout-info (azul), callout-success (verde), callout-warning (laranja) e callout-danger (vermelho).",
            },
        ],
    },
    {
        "id": "separadores",
        "titulo": "Linha separadora e notas de rodapé",
        "icone": "fa-minus",
        "intro": "Três traços em uma linha sozinha criam uma linha horizontal. Notas de rodapé usam [^1].",
        "exemplos": [
            {
                "codigo": "Fim da primeira parte.\n\n---\n\nO Java foi lançado em 1995[^1].\n\n[^1]: Pela Sun Microsystems.",
                "dica": "Deixe uma linha em branco antes de ---; sem ela, a linha de cima vira um título.",
            },
        ],
    },
]
