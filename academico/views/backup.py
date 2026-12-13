# Path: academico/views/backup.py
"""
"Meus backups" do professor: baixar a cópia de segurança completa e restaurá-la.
A lógica (o que entra, como restaura) está em academico/backup.py.

Restauração em dois passos: o envio do .zip só gera uma PRÉVIA (simulação desfeita no fim);
nada é gravado até o professor confirmar. O arquivo enviado fica numa pasta temporária do
servidor, referenciado só pela sessão, e é apagado ao confirmar, cancelar ou depois de 1 dia.
"""
import os
import secrets
import tempfile
import time
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import FileResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import backup as nucleo
from ..permissoes import eh_professor_ou_staff

PASTA_ENVIOS = Path(tempfile.gettempdir()) / 'docente_web_restauracao'
CHAVE_SESSAO = 'restauracao_backup'
TAMANHO_MAXIMO = 2 * 1024 ** 3          # 2 GiB
VALIDADE_ENVIO = 24 * 3600              # segundos


@login_required
@user_passes_test(eh_professor_ou_staff)
def meu_painel_backup(request):
    return render(request, 'academico/professor/gerenciar_meu_backup.html', {
        'resumo': nucleo.resumo_do_professor(request.user),
    })


@login_required
@user_passes_test(eh_professor_ou_staff)
def meu_exportar_backup_zip(request):
    """Gera o .zip num arquivo temporário (apagado ao fechar) e envia em partes."""
    arquivo = tempfile.TemporaryFile()
    nucleo.exportar(request.user, arquivo)
    arquivo.seek(0)
    nome = f"backup_docente_{request.user.username}_{timezone.localtime():%Y-%m-%d_%H%M}.zip"
    return FileResponse(arquivo, as_attachment=True, filename=nome, content_type='application/zip')


def _limpar_envios_antigos():
    if not PASTA_ENVIOS.exists():
        return
    limite = time.time() - VALIDADE_ENVIO
    for f in PASTA_ENVIOS.glob('*.zip'):
        try:
            if f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass


def _arquivo_da_sessao(request):
    info = request.session.get(CHAVE_SESSAO) or {}
    nome = info.get('arquivo', '')
    if not nome or info.get('usuario') != request.user.pk or '/' in nome or '\\' in nome:
        return None
    caminho = PASTA_ENVIOS / nome
    return caminho if caminho.is_file() else None


def _descartar(request):
    caminho = _arquivo_da_sessao(request)
    if caminho:
        try:
            caminho.unlink()
        except OSError:
            pass
    request.session.pop(CHAVE_SESSAO, None)


@login_required
@user_passes_test(eh_professor_ou_staff)
def meu_importar_backup_zip(request):
    """Recebe o .zip e mostra a prévia do que será restaurado (nada é gravado aqui)."""
    if request.method != 'POST':
        return redirect('meu_painel_backup')
    enviado = request.FILES.get('arquivo_zip')
    if not enviado:
        messages.error(request, "Escolha o arquivo .zip do backup.")
        return redirect('meu_painel_backup')
    if enviado.size > TAMANHO_MAXIMO:
        messages.error(request, "O arquivo é grande demais (máximo de 2 GB).")
        return redirect('meu_painel_backup')

    _descartar(request)              # um envio por vez
    _limpar_envios_antigos()
    PASTA_ENVIOS.mkdir(parents=True, exist_ok=True)
    nome = f"{secrets.token_hex(16)}.zip"
    caminho = PASTA_ENVIOS / nome
    with open(caminho, 'wb') as destino:
        for parte in enviado.chunks():
            destino.write(parte)

    try:
        previa = nucleo.restaurar(request.user, caminho, simular=True)
    except nucleo.BackupInvalido as erro:
        caminho.unlink(missing_ok=True)
        messages.error(request, str(erro))
        return redirect('meu_painel_backup')

    request.session[CHAVE_SESSAO] = {'arquivo': nome, 'usuario': request.user.pk, 'nome_original': enviado.name[:200]}
    return render(request, 'academico/professor/restauracao_backup.html', {
        'resultado': previa, 'previa': True, 'nome_arquivo': enviado.name,
    })


@login_required
@user_passes_test(eh_professor_ou_staff)
@require_POST
def confirmar_restauracao_backup(request):
    caminho = _arquivo_da_sessao(request)
    if not caminho:
        messages.error(request, "O arquivo enviado não está mais disponível. Envie o backup de novo.")
        return redirect('meu_painel_backup')
    nome_original = (request.session.get(CHAVE_SESSAO) or {}).get('nome_original', '')
    try:
        resultado = nucleo.restaurar(request.user, caminho, simular=False)
    except nucleo.BackupInvalido as erro:
        messages.error(request, str(erro))
        return redirect('meu_painel_backup')
    finally:
        _descartar(request)
    return render(request, 'academico/professor/restauracao_backup.html', {
        'resultado': resultado, 'previa': False, 'nome_arquivo': nome_original,
    })


@login_required
@user_passes_test(eh_professor_ou_staff)
@require_POST
def cancelar_restauracao_backup(request):
    _descartar(request)
    messages.info(request, "Restauração cancelada. Nada foi alterado.")
    return redirect('meu_painel_backup')
