# Path: provas/correcao.py
import cv2
import numpy as np

def processar_imagem_gabarito(image_path):
    """
    Função de Visão Computacional (OpenCV) para leitura da folha de respostas.
    Aqui é feita a detecção do modelo (A, B, C...) e das alternativas marcadas.
    """
    img = cv2.imread(image_path)
    if img is None:
        return 'Versao A', {}

    # TODO: Implementar a detecção de contornos, limiarização e contagem de pixels das bolhas.
    
    # Retorno simulado para validação do fluxo do sistema:
    # {1: 'A', 2: 'B', 3: 'C', ...}
    respostas_exemplo = {1: 'A', 2: 'B', 3: 'C'} 
    return 'Versao A', respostas_exemplo


def calcular_correcao_prova(correcao_instancia, prova_mestra):
    """
    Processa a imagem enviada, identifica a versão, cruza com o gabarito oficial
    e calcula a nota final obtida pelo aluno.
    """
    imagem_path = correcao_instancia.imagem_gabarito.path
    
    # 1. Executa o motor OpenCV na imagem da foto
    nome_modelo_detectado, respostas_aluno = processar_imagem_gabarito(imagem_path)
    
    # 2. Busca a versão correspondente da prova (ex: 'Versão A')
    versao_prova = prova_mestra.versoes.filter(nome_versao__icontains=nome_modelo_detectado).first()
    if not versao_prova:
        versao_prova = prova_mestra.versoes.first()  # Fallback de segurança
        
    correcao_instancia.versao_prova = versao_prova
    
    # 3. Compara as respostas do aluno com o gabarito oficial da versão
    nota_total = 0.0
    gabarito_oficial = {item.ordem: item.questao.alternativa_correta for item in versao_prova.itens.all()}
    
    for questao_num, resp_aluno in respostas_aluno.items():
        resposta_certa = gabarito_oficial.get(questao_num)
        if resp_aluno and resp_aluno == resposta_certa:
            item_versao = versao_prova.itens.filter(ordem=questao_num).first()
            if item_versao:
                nota_total += float(item_versao.nota)
    
    # 4. Atualiza os dados da correção
    correcao_instancia.nota_obtida = nota_total
    correcao_instancia.processado = True
    correcao_instancia.save()
    
    return nota_total