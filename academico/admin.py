# Path: academico/views/admin.py
import os
import io
import zipfile
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.contrib.admin.views.decorators import staff_member_required
from academico.models import Aula

@staff_member_required
def gerenciar_imagens(request):
    media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
    if not os.path.exists(media_path):
        os.makedirs(media_path)
    
    imagens = []
    for nome_arquivo in os.listdir(media_path):
        caminho_completo = os.path.join(media_path, nome_arquivo)
        if os.path.isfile(caminho_completo):
            url = os.path.join(settings.MEDIA_URL, 'aulas', nome_arquivo)
            esta_em_uso = Aula.objects.filter(conteudo__contains=nome_arquivo).exists()
            imagens.append({
                'nome': nome_arquivo,
                'url': url,
                'em_uso': esta_em_uso
            })
    
    return render(request, 'academico/admin/gerenciar_imagens.html', {'imagens': imagens})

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
            if arquivo.name.endswith('.zip'):
                try:
                    with zipfile.ZipFile(arquivo, 'r') as zip_ref:
                        for nome_arquivo in zip_ref.namelist():
                            if nome_arquivo.endswith('/') or '__MACOSX' in nome_arquivo:
                                continue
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
    Gera e baixa um arquivo PDF contendo os detalhes (nome, URL pública, status de uso) 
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

    # Monta os dados para a tabela do PDF com a coluna de URL Pública
    dados_tabela = [[
        Paragraph("Nome do Arquivo", header_style),
        Paragraph("URL Pública", header_style),
        Paragraph("Status", header_style)
    ]]

    for nome_arquivo in os.listdir(media_path):
        if imagens_selecionadas and nome_arquivo not in imagens_selecionadas:
            continue
        
        caminho_completo = os.path.join(media_path, nome_arquivo)
        if os.path.isfile(caminho_completo):
            url_publica = os.path.join(settings.MEDIA_URL, 'aulas', nome_arquivo)
            esta_em_uso = Aula.objects.filter(conteudo__contains=nome_arquivo).exists()
            status_str = "Em Uso" if esta_em_uso else "Disponível"
            
            dados_tabela.append([
                Paragraph(nome_arquivo, body_style),
                Paragraph(url_publica, body_style),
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

@staff_member_required
def excluir_imagem(request, nome_imagem):
    caminho_completo = os.path.join(settings.MEDIA_ROOT, 'aulas', nome_imagem)
    if os.path.exists(caminho_completo):
        os.remove(caminho_completo)
        messages.success(request, f"Imagem '{nome_imagem}' excluída com sucesso.")
    else:
        messages.error(request, "Imagem não encontrada.")
    return redirect('gerenciar_imagens')

@staff_member_required
def excluir_imagens_selecionadas(request):
    if request.method == 'POST':
        imagens_selecionadas = request.POST.getlist('imagens_selecionadas')
        media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
        count = 0
        for nome in imagens_selecionadas:
            caminho = os.path.join(media_path, nome)
            if os.path.isfile(caminho):
                os.remove(caminho)
                count += 1
        messages.success(request, f"{count} imagem(ns) excluída(s) com sucesso.")
    return redirect('gerenciar_imagens')

@staff_member_required
def excluir_tudo_nao_usado(request):
    media_path = os.path.join(settings.MEDIA_ROOT, 'aulas')
    if os.path.exists(media_path):
        count = 0
        for nome_arquivo in os.listdir(media_path):
            caminho = os.path.join(media_path, nome_arquivo)
            if os.path.isfile(caminho):
                esta_em_uso = Aula.objects.filter(conteudo__contains=nome_arquivo).exists()
                if not esta_em_uso:
                    os.remove(caminho)
                    count += 1
        messages.success(request, f"Limpeza concluída! {count} imagem(ns) não utilizada(s) foram removidas.")
    return redirect('gerenciar_imagens')


# ==========================================
# REGISTRO DOS MODELOS NO DJANGO ADMIN
# ==========================================
from django.contrib import admin as django_admin  # noqa: E402
from academico.models import Disciplina, Instituicao, Turma  # noqa: E402


@django_admin.register(Instituicao)
class InstituicaoAdmin(django_admin.ModelAdmin):
    list_display = ("nome", "professor")
    search_fields = ("nome",)
    list_filter = ("professor",)


@django_admin.register(Disciplina)
class DisciplinaAdmin(django_admin.ModelAdmin):
    list_display = ("codigo", "nome", "area", "professor", "data_atualizacao")
    search_fields = ("codigo", "nome")
    list_filter = ("professor", "area")
    readonly_fields = ("codigo", "data_criacao", "data_atualizacao")


@django_admin.register(Turma)
class TurmaAdmin(django_admin.ModelAdmin):
    list_display = ("nome", "ano", "professor", "instituicao", "codigo_convite")
    search_fields = ("nome", "codigo_convite", "instituicao__nome")
    list_filter = ("professor", "ano", "instituicao")
    filter_horizontal = ("disciplinas",)
    readonly_fields = ("codigo_convite",)
