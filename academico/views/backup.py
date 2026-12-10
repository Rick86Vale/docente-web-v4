# Path: academico/views/backup.py

import os
import json
import zipfile
import tempfile
from pathlib import Path
from django.contrib.auth.decorators import user_passes_test
from ..permissoes import eh_professor_ou_staff
from django.core import serializers
from django.http import HttpResponse, Http404
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.shortcuts import render, redirect
from django.contrib import messages
from usuarios.models import ConfiguracaoBackup

@login_required
@user_passes_test(eh_professor_ou_staff)
def meu_painel_backup(request):
    """
    Painel onde o próprio professor gerencia a periodicidade e aciona o backup.
    """
    config, created = ConfiguracaoBackup.objects.get_or_create(professor=request.user)
    
    if request.method == 'POST':
        frequencia = request.POST.get('frequencia')
        config.frequencia = frequencia
        config.save()
        messages.success(request, "Sua preferência de backup automático foi atualizada com sucesso!")
        return redirect('meu_painel_backup')

    context = {
        'config': config,
    }
    return render(request, 'academico/professor/gerenciar_meu_backup.html', context)


@login_required
@user_passes_test(eh_professor_ou_staff)
def meu_exportar_backup_zip(request):
    """
    Gera e baixa um arquivo .zip contendo os dados textuais (JSON) e mídias do professor logado.
    """
    professor = request.user

    from academico.models import Instituicao, Disciplina, Turma

    # Filtra os dados de forma segura baseando-se nos relacionamentos existentes
    instituicoes_qs = Instituicao.objects.filter(professor=professor)
    
    # Se Disciplina possui campo 'professor' ou 'criado_por'
    try:
        disciplinas_qs = Disciplina.objects.filter(professor=professor)
    except Exception:
        try:
            disciplinas_qs = Disciplina.objects.filter(criado_por=professor)
        except Exception:
            disciplinas_qs = Disciplina.objects.none()

    # Turmas do professor (com ou sem instituição)
    turmas_qs = Turma.objects.filter(professor=professor)

    dados_exportacao = {
        "usuario_id": professor.id,
        "username": professor.username,
        "email": professor.email,
        "instituicoes": json.loads(serializers.serialize('json', instituicoes_qs)),
        "disciplinas": json.loads(serializers.serialize('json', disciplinas_qs)),
        "turmas": json.loads(serializers.serialize('json', turmas_qs)),
    }

    temp_dir = tempfile.mkdtemp()
    zip_filename = f"backup_completo_{professor.username}.zip"
    zip_path = os.path.join(temp_dir, zip_filename)

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        json_str = json.dumps(dados_exportacao, indent=4, ensure_ascii=False)
        zip_file.writestr("dados_banco.json", json_str)

        media_root = Path(settings.MEDIA_ROOT)
        if media_root.exists():
            for file_path in media_root.glob('**/*'):
                if file_path.is_file():
                    arcname = file_path.relative_to(media_root)
                    zip_file.write(file_path, f"media/{arcname}")

    if os.path.exists(zip_path):
        with open(zip_path, 'rb') as fh:
            response = HttpResponse(fh.read(), content_type="application/zip")
            response['Content-Disposition'] = f'attachment; filename="{zip_filename}"'
            return response

    raise Http404("Erro ao gerar o arquivo de backup.")

@login_required
@user_passes_test(eh_professor_ou_staff)
def meu_importar_backup_zip(request):
    """
    Processa o upload do arquivo .zip enviado pelo professor, restaurando dados e mídias.
    """
    if request.method == 'POST' and request.FILES.get('arquivo_zip'):
        arquivo_zip = request.FILES['arquivo_zip']
        
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                zip_path = os.path.join(temp_dir, 'upload.zip')
                with open(zip_path, 'wb+') as destination:
                    for chunk in arquivo_zip.chunks():
                        destination.write(chunk)
                
                with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                    zip_ref.extractall(temp_dir)
                
                # 1. PROCESSAR E RESTAURAR OS DADOS DO JSON COM VÍNCULO AO USUÁRIO
                json_path = Path(temp_dir) / 'dados_banco.json'
                if json_path.exists():
                    with open(json_path, 'r', encoding='utf-8') as f:
                        dados_backup = json.load(f)
                    
                    from academico.models import Instituicao, Disciplina, Turma
                    
                    # Restaura Instituições e garante que pertençam ao professor logado
                    for item in dados_backup.get("instituicoes", []):
                        fields = item.get("fields", {})
                        # Remove IDs antigos para o banco gerar novos ou mapear corretamente
                        Instituicao.objects.get_or_create(nome=fields.get('nome'), professor=request.user)

                    # Restaura Disciplinas vinculando ao professor logado
                    for item in dados_backup.get("disciplinas", []):
                        fields = item.get("fields", {})
                        Disc, created = Disciplina.objects.update_or_create(
                            codigo=fields.get('codigo'),
                            defaults={
                                'nome': fields.get('nome'),
                                'descricao': fields.get('descricao', ''),
                                'professor': request.user
                            }
                        )

                    # Restaura Turmas (pertencem ao professor; a instituição é opcional)
                    insts_backup = {i.get("pk"): i.get("fields", {}).get("nome") for i in dados_backup.get("instituicoes", [])}
                    for item in dados_backup.get("turmas", []):
                        fields = item.get("fields", {})
                        nome_inst = insts_backup.get(fields.get('instituicao'))
                        inst = Instituicao.objects.filter(professor=request.user, nome=nome_inst).first() if nome_inst else None
                        Turma.objects.update_or_create(
                            nome=fields.get('nome'),
                            professor=request.user,
                            defaults={
                                'ano': fields.get('ano'),
                                'instituicao': inst,
                                'codigo_convite': fields.get('codigo_convite')
                            }
                        )

                # 2. PROCESSAR OS ARQUIVOS DE MÍDIA
                extracted_media = Path(temp_dir) / 'media'
                if extracted_media.exists():
                    import shutil
                    media_root = Path(settings.MEDIA_ROOT)
                    media_root.mkdir(parents=True, exist_ok=True)
                    for item in extracted_media.iterdir():
                        destino_item = media_root / item.name
                        if item.is_dir():
                            if destino_item.exists():
                                shutil.rmtree(destino_item)
                            shutil.copytree(item, destino_item)
                        else:
                            shutil.copy2(item, destino_item)

            messages.success(request, "Backup e estrutura completos restaurados com sucesso na sua conta!")
            return redirect('meu_painel_backup')
            
        except Exception as e:
            messages.error(request, f"Erro ao processar o arquivo de backup: {str(e)}")
            return redirect('meu_importar_backup_zip')

    return render(request, 'academico/professor/importar_meu_backup.html')