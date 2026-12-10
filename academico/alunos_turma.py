# Path: academico/alunos_turma.py
"""
Inclusão de alunos em uma turma pelo professor (formulário manual e importação CSV).

Regra única para os dois caminhos (`incluir_aluno`):
  1. Matrícula informada e já existente (conta de ALUNO)  -> vincula essa conta à turma.
  2. E-mail informado e de exatamente uma conta de ALUNO  -> vincula essa conta à turma.
  3. Caso contrário -> cria a conta (tipo ALUNO, matrícula gerada como no autocadastro,
     ou a matrícula informada) com senha provisória, e vincula à turma.
Nunca altera nome/e-mail/senha de uma conta existente. Contas de professor/admin
nunca são vinculadas como aluno.
"""
import csv
import io
import re
import secrets
import unicodedata
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from usuarios.forms import gerar_matricula
from usuarios.models import CustomUser

from .models import Aluno

TAMANHO_MAX_CSV = 1024 * 1024  # 1 MB
LINHAS_MAX_CSV = 1000
ALFABETO_SENHA = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"  # sem 0/O, 1/l/I
RE_MATRICULA = re.compile(r"^[\w.@+-]{3,150}$")

# Cabeçalhos aceitos (normalizados: minúsculas, sem acento, espaços -> "_")
ALIASES = {
    "nome": "nome", "primeiro_nome": "nome", "first_name": "nome",
    "sobrenome": "sobrenome", "ultimo_nome": "sobrenome", "last_name": "sobrenome",
    "nome_completo": "nome_completo", "aluno": "nome_completo", "nome_do_aluno": "nome_completo",
    "email": "email", "e-mail": "email", "e_mail": "email",
    "matricula": "matricula", "usuario": "matricula", "login": "matricula", "username": "matricula",
}


class ErroInclusao(Exception):
    """Motivo amigável para não incluir um aluno (vira mensagem na tela / relatório do CSV)."""


@dataclass
class ResultadoInclusao:
    situacao: str            # "criado", "vinculado" ou "ja_na_turma"
    aluno: Aluno
    senha_provisoria: str = ""


@dataclass
class ResultadoImportacao:
    criados: list = field(default_factory=list)       # [(linha, aluno, senha)]
    vinculados: list = field(default_factory=list)    # [(linha, aluno)]
    ja_na_turma: list = field(default_factory=list)   # [(linha, aluno)]
    ignorados: list = field(default_factory=list)     # [(linha, motivo)]
    erro_arquivo: str = ""                            # erro que impede ler o arquivo todo

    @property
    def adicionados(self):
        return len(self.criados) + len(self.vinculados)


def gerar_senha_provisoria(tamanho=10):
    return "".join(secrets.choice(ALFABETO_SENHA) for _ in range(tamanho))


def separar_nome_completo(nome_completo):
    partes = nome_completo.split()
    return (partes[0], " ".join(partes[1:])) if partes else ("", "")


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "_", texto.strip().lower())


# ---------------------------------------------------------------------------
# Inclusão de um aluno (usada pelo formulário manual e por cada linha do CSV)
# ---------------------------------------------------------------------------
def incluir_aluno(turma, *, nome="", sobrenome="", email="", matricula=""):
    nome, sobrenome = " ".join(nome.split()), " ".join(sobrenome.split())
    email, matricula = email.strip().lower(), matricula.strip()

    if email:
        try:
            validate_email(email)
        except ValidationError:
            raise ErroInclusao(f"e-mail inválido ({email})")
    if matricula and not RE_MATRICULA.match(matricula):
        raise ErroInclusao("matrícula inválida (use letras, números e . @ + - _, de 3 a 150 caracteres)")

    # 1 e 2: conta já existente
    user = None
    if matricula:
        user = CustomUser.objects.filter(username__iexact=matricula).first()
        if user and (user.tipo_usuario != "ALUNO" or user.is_staff):
            raise ErroInclusao(f"a matrícula {matricula} pertence a uma conta que não é de aluno")
    if user is None and email:
        contas = list(CustomUser.objects.filter(email__iexact=email)[:2])
        if len(contas) > 1:
            raise ErroInclusao(f"há mais de uma conta com o e-mail {email}; informe a matrícula")
        if contas:
            if contas[0].tipo_usuario != "ALUNO" or contas[0].is_staff:
                raise ErroInclusao(f"o e-mail {email} pertence a uma conta que não é de aluno")
            user = contas[0]

    if user is not None:
        aluno, _ = Aluno.objects.get_or_create(user=user)
        if aluno.turmas.filter(pk=turma.pk).exists():
            return ResultadoInclusao("ja_na_turma", aluno)
        aluno.turmas.add(turma)
        return ResultadoInclusao("vinculado", aluno)

    # 3: conta nova
    if not nome or not sobrenome:
        raise ErroInclusao("para cadastrar um aluno novo, informe nome e sobrenome")
    senha = gerar_senha_provisoria()
    with transaction.atomic():
        user = CustomUser(
            username=matricula or gerar_matricula(nome, sobrenome),
            first_name=nome[:150], last_name=sobrenome[:150], email=email, tipo_usuario="ALUNO",
        )
        user.set_password(senha)
        user.save()
        aluno = Aluno.objects.create(user=user)
        aluno.turmas.add(turma)
    return ResultadoInclusao("criado", aluno, senha)


# ---------------------------------------------------------------------------
# Importação CSV
# ---------------------------------------------------------------------------
def _ler_texto(arquivo):
    bruto = arquivo.read(TAMANHO_MAX_CSV + 1)
    if len(bruto) > TAMANHO_MAX_CSV:
        raise ErroInclusao("arquivo maior que 1 MB")
    for codificacao in ("utf-8-sig", "cp1252"):  # UTF-8 (com/sem BOM) ou o padrão do Excel no Windows
        try:
            return bruto.decode(codificacao)
        except UnicodeDecodeError:
            continue
    raise ErroInclusao("não foi possível ler o arquivo; salve-o como CSV UTF-8")


def importar_alunos_csv(arquivo, turma):
    """Lê o CSV e inclui cada linha com `incluir_aluno`. Nunca lança exceção para a view."""
    resultado = ResultadoImportacao()
    try:
        texto = _ler_texto(arquivo)
    except ErroInclusao as e:
        resultado.erro_arquivo = str(e)
        return resultado
    if not texto.strip():
        resultado.erro_arquivo = "o arquivo está vazio"
        return resultado

    primeira_linha = texto.lstrip().splitlines()[0]
    separador = ";" if primeira_linha.count(";") >= primeira_linha.count(",") else ","
    leitor = csv.reader(io.StringIO(texto), delimiter=separador)

    cabecalho = next(leitor, [])
    colunas = {}
    for i, titulo in enumerate(cabecalho):
        chave = ALIASES.get(_normalizar(titulo))
        if chave and chave not in colunas:
            colunas[chave] = i
    tem_nome = ("nome" in colunas and "sobrenome" in colunas) or "nome_completo" in colunas
    if not (tem_nome or "matricula" in colunas or "email" in colunas):
        resultado.erro_arquivo = ("cabeçalho não reconhecido. A primeira linha deve ter as colunas "
                                  "nome;sobrenome;email;matricula (ou nome_completo;email;matricula)")
        return resultado

    vistos = set()
    for numero, linha in enumerate(leitor, start=2):  # linha 1 = cabeçalho
        if numero - 1 > LINHAS_MAX_CSV:
            resultado.ignorados.append((numero, f"limite de {LINHAS_MAX_CSV} alunos por arquivo atingido; o restante foi ignorado"))
            break
        if not any(c.strip() for c in linha):
            continue  # linha em branco
        valor = lambda chave: linha[colunas[chave]].strip() if chave in colunas and colunas[chave] < len(linha) else ""
        nome, sobrenome = valor("nome"), valor("sobrenome")
        if not (nome and sobrenome) and valor("nome_completo"):
            nome, sobrenome = separar_nome_completo(valor("nome_completo"))
        email, matricula = valor("email"), valor("matricula")

        chave_dup = (matricula.lower() or email.lower() or f"{nome} {sobrenome}".lower())
        if chave_dup in vistos:
            resultado.ignorados.append((numero, "repetido no próprio arquivo"))
            continue
        vistos.add(chave_dup)

        try:
            r = incluir_aluno(turma, nome=nome, sobrenome=sobrenome, email=email, matricula=matricula)
        except ErroInclusao as e:
            resultado.ignorados.append((numero, str(e)))
            continue
        except Exception:  # erro inesperado numa linha não derruba a importação
            resultado.ignorados.append((numero, "erro inesperado ao gravar esta linha"))
            continue
        if r.situacao == "criado":
            resultado.criados.append((numero, r.aluno, r.senha_provisoria))
        elif r.situacao == "vinculado":
            resultado.vinculados.append((numero, r.aluno))
        else:
            resultado.ja_na_turma.append((numero, r.aluno))
    return resultado
