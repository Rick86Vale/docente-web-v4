# Path: provas/views/__init__.py
from .gerenciamento import (
    listar_provas,
    criar_prova,
    editar_prova,
    excluir_prova,
    duplicar_prova,
    detalhe_versao_prova,
    imprimir_todas_versoes,
    imprimir_gabarito,
    folha_resposta_generica,
)
from .celular import corrigir_prova_celular