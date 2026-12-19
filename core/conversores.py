# Path: core/conversores.py
"""
Conversores de rota: a URL mostra o UUID público do registro, a view recebe o ID interno.

    path('turmas/<turma:pk>/', ...)   ->   /turmas/3f2b9c1e-.../

- Entrada (to_python): UUID da URL -> pk. UUID inexistente -> a rota não casa (404),
  e um ID numérico na URL também não casa (não há mais enumeração por /turmas/5/).
- Saída (to_url): aceita o objeto, o UUID ou o pk (ex.: {% url 'detalhes_turma' turma %},
  {% url 'detalhes_turma' turma.uuid %} ou redirect('detalhes_turma', pk=turma.pk)).
  Passar o pk custa uma consulta; nos templates prefira o objeto ou .uuid.

IMPORTANTE: o conversor só traduz o identificador. A autorização continua sendo feita
em cada view (login_required, user_passes_test e filtros por professor/criador/turma).
"""
import uuid as uuid_lib

from django.apps import apps
from django.urls import register_converter

REGEX_UUID = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


class ConversorUUIDModelo:
    regex = REGEX_UUID
    modelo = None  # "app_label.Modelo", definido em cada subclasse (ver registrar)

    @property
    def manager(self):
        return apps.get_model(self.modelo)._base_manager

    def to_python(self, valor):
        pk = self.manager.filter(uuid=valor).values_list("pk", flat=True).first()
        if pk is None:
            raise ValueError("registro inexistente")
        return pk

    def to_url(self, valor):
        if valor is None or valor == "":
            raise ValueError("identificador vazio")
        if isinstance(valor, uuid_lib.UUID):
            return str(valor)
        if hasattr(valor, "uuid") and hasattr(valor, "_meta"):  # instância do modelo
            return str(valor.uuid)
        texto = str(valor)
        if texto.isdigit():  # pk interno -> busca o UUID
            u = self.manager.filter(pk=int(texto)).values_list("uuid", flat=True).first()
            if u is None:
                raise ValueError("registro inexistente")
            return str(u)
        return str(uuid_lib.UUID(texto))  # string UUID (valida o formato)


CONVERSORES = {
    "instituicao": "academico.Instituicao",
    "area": "academico.AreaConhecimento",
    "disciplina": "academico.Disciplina",
    "turma": "academico.Turma",
    "aula": "academico.Aula",
    "aluno": "academico.Aluno",
    "tutorial": "academico.Tutorial",
    "aviso": "academico.Aviso",
    "evento": "academico.Evento",
    "questao": "questoes.Questao",
    "questionario": "questoes.Questionario",
    "quiz": "questoes.QuizCapitulo",
    "partida": "quiz.PartidaQuiz",
    "usuario": "usuarios.CustomUser",
    "registro": "registro_notas.RegistroNotas",
    "atividade": "registro_notas.Atividade",
    "plano": "planos.PlanoAula",
}


def registrar():
    """Registra os conversores (idempotente: pode ser chamada mais de uma vez)."""
    from django.urls.converters import get_converters
    existentes = get_converters()
    for nome, modelo in CONVERSORES.items():
        if nome not in existentes:
            classe = type(f"Conversor_{nome}", (ConversorUUIDModelo,), {"modelo": modelo})
            register_converter(classe, nome)
