# Path: academico/views/admin.py
import io
import os
from django.shortcuts import get_object_or_404, redirect, render
from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Prefetch
from django.contrib.admin.views.decorators import staff_member_required
from ..models import Turma, Instituicao, Aluno, Disciplina
from academico.models import Aula

from django.contrib.auth import get_user_model


import zipfile
from django.http import HttpResponse


User = get_user_model()

# --- ADMINISTRADOR ---
@staff_member_required
def dashboard_administrativo(request):
    # Buscamos professores com suas instituições e disciplinas, 
    # sem tentar prefetchar campos inexistentes na Turma
    professores = User.objects.filter(tipo_usuario='PROFESSOR').prefetch_related(
        'instituicao_set',
        Prefetch('disciplina_set', queryset=Disciplina.objects.annotate(
            n_alunos=Count('turmas__alunos_na_turma', distinct=True)).order_by('nome')),
    ).annotate(
        n_turmas=Count('turmas_professor', distinct=True),
        n_alunos=Count('turmas_professor__alunos_na_turma', distinct=True),
    )
    
    turmas = Turma.objects.all() # Prefetch simplificado

    context = {
        'professores': professores,
        'turmas': turmas,
        'total_disciplinas_geral': Disciplina.objects.count(),
        'total_alunos_geral': Aluno.objects.count(),
    }
    return render(request, 'academico/admin_dashboard.html', context)



@staff_member_required
def excluir_turma_admin(request, turma_id):
    """Exclusão de turmas com permissão de administrador."""
    turma = get_object_or_404(Turma, pk=turma_id)
    nome_turma = turma.nome
    turma.delete()
    messages.success(request, f"Turma '{nome_turma}' excluída com sucesso.")
    return redirect('admin_dashboard')

from collections import defaultdict




def dashboard(request):
    disciplinas = Disciplina.objects.all().select_related('professor')
    disciplinas_por_professor = defaultdict(list)
    
    for d in disciplinas:
        disciplinas_por_professor[d.professor].append(d)
        
    return render(request, 'dashboard.html', {
        'disciplinas_por_professor': dict(disciplinas_por_professor)
    })


@staff_member_required
def gerenciar_imagens(request):
    media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
    if not os.path.exists(media_path):
        os.makedirs(media_path)
    
    imagens = []
    for nome_arquivo in os.listdir(media_path):
        caminho_url = os.path.join(settings.MEDIA_URL, 'aulas', nome_arquivo)
        # Verifica se o nome do arquivo está em alguma aula
        esta_em_uso = Aula.objects.filter(conteudo__contains=nome_arquivo).exists()
        
        imagens.append({
            'nome': nome_arquivo,
            'url': caminho_url,
            'em_uso': esta_em_uso
        })
    
    return render(request, 'academico/admin/gerenciar_imagens.html', {'imagens': imagens})

@staff_member_required
def excluir_imagem(request, nome_imagem):
    caminho_completo = os.path.join(settings.MEDIA_ROOT, 'aulas', nome_imagem)
    
    # Checagem de segurança
    if Aula.objects.filter(conteudo__contains=nome_imagem).exists():
        messages.error(request, "Esta imagem está sendo usada em uma aula e não pode ser excluída.")
    else:
        if os.path.exists(caminho_completo):
            os.remove(caminho_completo)
            messages.success(request, f"Imagem {nome_imagem} excluída com sucesso.")
    
    return redirect('gerenciar_imagens')

@staff_member_required
def excluir_imagens_selecionadas(request):
    if request.method == 'POST':
        ids_para_excluir = request.POST.getlist('imagens_selecionadas')
        contagem = 0
        
        for nome_imagem in ids_para_excluir:
            # Verifica novamente se não está em uso (segurança)
            if not Aula.objects.filter(conteudo__contains=nome_imagem).exists():
                caminho = os.path.join(settings.MEDIA_ROOT, 'aulas', nome_imagem)
                if os.path.exists(caminho):
                    os.remove(caminho)
                    contagem += 1
        
        if contagem > 0:
            messages.success(request, f"{contagem} imagem(ns) excluída(s) com sucesso.")
        else:
            messages.warning(request, "Nenhuma imagem válida foi selecionada.")
            
    return redirect('gerenciar_imagens')

@staff_member_required
def excluir_tudo_nao_usado(request):
    media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
    contagem = 0
    
    if os.path.exists(media_path):
        for nome_arquivo in os.listdir(media_path):
            # Verifica se NÃO está em uso
            if not Aula.objects.filter(conteudo__contains=nome_arquivo).exists():
                caminho_completo = os.path.join(media_path, nome_arquivo)
                if os.path.exists(caminho_completo):
                    os.remove(caminho_completo)
                    contagem += 1
    
    if contagem > 0:
        messages.success(request, f"Limpeza concluída! {contagem} imagens não utilizadas foram removidas.")
    else:
        messages.info(request, "Nenhuma imagem desnecessária foi encontrada para excluir.")
        
    return redirect('gerenciar_imagens')





@staff_member_required
def detalhes_imagem(request, nome_imagem):
    caminho_completo = os.path.join(settings.MEDIA_ROOT, 'aulas', nome_imagem)
    if not os.path.exists(caminho_completo):
        messages.error(request, "Imagem não encontrada.")
        return redirect('gerenciar_imagens')
    
    caminho_url = os.path.join(settings.MEDIA_URL, 'aulas', nome_imagem)
    esta_em_uso = Aula.objects.filter(conteudo__contains=nome_imagem).exists()
    
    context = {
        'nome': nome_imagem,
        'url': caminho_url,
        'diretorio': caminho_completo,
        'em_uso': esta_em_uso
    }
    return render(request, 'academico/admin/detalhes_imagem.html', context)

@staff_member_required
def baixar_backup_imagens_zip(request):
    """
    Gera e baixa um arquivo ZIP contendo as imagens selecionadas via POST 
    ou todas as imagens se nenhuma específica for marcada.
    """
    if request.method == 'POST':
        imagens_selecionadas = request.POST.getlist('imagens_selecionadas')
    else:
        imagens_selecionadas = []

    media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
    if not os.path.exists(media_path):
        messages.error(request, "Diretório de imagens não encontrado.")
        return redirect('gerenciar_imagens')

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        for nome_arquivo in os.listdir(media_path):
            # Se o usuário marcou alguma, filtra apenas as selecionadas. Se não marcou nenhuma, baixa todas.
            if imagens_selecionadas and nome_arquivo not in imagens_selecionadas:
                continue
            
            caminho_completo = os.path.join(media_path, nome_arquivo)
            if os.path.isfile(caminho_completo):
                zip_file.write(caminho_completo, arcname=nome_arquivo)

    zip_buffer.seek(0)
    response = HttpResponse(zip_buffer.read(), content_type='application/zip')
    nome_zip = "backup_imagens_selecionadas.zip" if imagens_selecionadas else "backup_todas_imagens.zip"
    response['Content-Disposition'] = f'attachment; filename="{nome_zip}"'
    return response



@staff_member_required
def importar_imagens(request):
    """
    Processa o upload de um arquivo ZIP contendo imagens ou de múltiplas imagens avulsas,
    salvando-as diretamente no diretório media/aulas/.
    """
    if request.method == 'POST':
        arquivos = request.FILES.getlist('imagens_upload')
        if not arquivos:
            messages.error(request, "Nenhum arquivo foi selecionado para importação.")
            return redirect('gerenciar_imagens')

        media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
        if not os.path.exists(media_path):
            os.makedirs(media_path)

        importados_count = 0
        
        for arquivo in arquivos:
            # Verifica se é um arquivo ZIP para descompactar
            if arquivo.name.endswith('.zip'):
                try:
                    with zipfile.ZipFile(arquivo, 'r') as zip_ref:
                        for nome_arquivo in zip_ref.namelist():
                            # Ignora diretórios e arquivos indesejados (como __MACOSX)
                            if nome_arquivo.endswith('/') or '__MACOSX' in nome_arquivo:
                                continue
                            
                            # Extrai apenas o nome base do arquivo para evitar subpastas indesejadas
                            nome_base = os.path.basename(nome_arquivo)
                            if not nome_base:
                                continue
                                
                            destino_path = os.path.join(media_path, nome_base)
                            with zip_ref.open(nome_arquivo) as origem, open(destino_path, 'wb') as destino:
                                destino.write(origem.read())
                            importados_count += 1
                except Exception as e:
                    messages.error(request, f"Erro ao processar o arquivo ZIP {arquivo.name}: {e}")
            else:
                # Caso seja uma imagem avulsa
                destino_path = os.path.join(media_path, arquivo.name)
                with open(destino_path, 'wb+') as destino:
                    for chunk in arquivo.chunks():
                        destino.write(chunk)
                importados_count += 1

        if importados_count > 0:
            messages.success(request, f"{importados_count} arquivo(s) importado(s) com sucesso!")
        else:
            messages.warning(request, "Nenhuma imagem válida foi encontrada no arquivo enviado.")

    return redirect('gerenciar_imagens')


@staff_member_required
def gerar_pdf_detalhes_imagens(request):
    """
    Gera e baixa um arquivo PDF contendo os detalhes (nome, diretório, status de uso) 
    das imagens selecionadas pelo administrador.
    """
    if request.method == 'POST':
        imagens_selecionadas = request.POST.getlist('imagens_selecionadas')
    else:
        imagens_selecionadas = []

    media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
    if not os.path.exists(media_path):
        messages.error(request, "Diretório de imagens não encontrado.")
        return redirect('gerenciar_imagens')

    # Importações do ReportLab
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors

    response = HttpResponse(content_type='application/pdf')
    nome_pdf = "relatorio_imagens_selecionadas.pdf" if imagens_selecionadas else "relatorio_todas_imagens.pdf"
    response['Content-Disposition'] = f'attachment; filename="{nome_pdf}"'

    doc = SimpleDocTemplate(response, pagesize=letter, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    story = []

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'TitleStyle',
        parent=styles['Heading1'],
        fontSize=16,
        textColor=colors.HexColor('#061c78'),
        spaceAfter=15
    )
    body_style = ParagraphStyle(
        'BodyStyle',
        parent=styles['Normal'],
        fontSize=9,
        textColor=colors.HexColor('#333333')
    )
    header_style = ParagraphStyle(
        'HeaderStyle',
        parent=styles['Normal'],
        fontSize=10,
        textColor=colors.white,
        fontName='Helvetica-Bold'
    )

    titulo_relatorio = "Relatório de Detalhes - Imagens Selecionadas" if imagens_selecionadas else "Relatório Geral de Imagens Cadastradas"
    story.append(Paragraph(titulo_relatorio, title_style))
    story.append(Spacer(1, 10))

    # Monta os dados para a tabela do PDF
    dados_tabela = [[
        Paragraph("Nome do Arquivo", header_style),
        Paragraph("Diretório Completo", header_style),
        Paragraph("Status", header_style)
    ]]

    for nome_arquivo in os.listdir(media_path):
        if imagens_selecionadas and nome_arquivo not in imagens_selecionadas:
            continue
        
        caminho_completo = os.path.join(media_path, nome_arquivo)
        if os.path.isfile(caminho_completo):
            esta_em_uso = Aula.objects.filter(conteudo__contains=nome_arquivo).exists()
            status_str = "Em Uso" if esta_em_uso else "Disponível"
            
            dados_tabela.append([
                Paragraph(nome_arquivo, body_style),
                Paragraph(caminho_completo, body_style),
                Paragraph(status_str, body_style)
            ])

    if len(dados_tabela) > 1:
        tabela = Table(dados_tabela, colWidths=[130, 310, 100])
        tabela.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#16ac75')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
            ('TOPPADDING', (0, 0), (-1, 0), 6),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9f9f9')]),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dcdcdc')),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 5),
            ('TOPPADDING', (0, 1), (-1, -1), 5),
        ]))
        story.append(tabela)
    else:
        story.append(Paragraph("Nenhuma imagem encontrada para os critérios selecionados.", body_style))

    doc.build(story)
    return response