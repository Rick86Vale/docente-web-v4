# Path: usuarios/autenticacao.py
"""
Login com limite de tentativas (vale para a tela de login e para o /admin/).

Depois de LOGIN_POR_USUARIO senhas erradas para a mesma conta, ou LOGIN_POR_IP a partir do mesmo
endereço, em JANELA_SEGUNDOS, o login fica recusado até a janela passar (mesmo com a senha certa).
Um login bem-sucedido zera o contador da conta.
"""
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver

from core import limites


def _usuario(credenciais):
    return (credenciais or {}).get('username') or ''


def login_bloqueado(request, username):
    return (limites.bloqueado('login-usuario', username, limites.LOGIN_POR_USUARIO)
            or limites.bloqueado('login-ip', limites.ip_do_pedido(request), limites.LOGIN_POR_IP))


class BackendComLimite(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if request is not None and login_bloqueado(request, username or kwargs.get('username') or ''):
            return None
        return super().authenticate(request, username=username, password=password, **kwargs)


@receiver(user_login_failed)
def _contar_falha(sender, credentials, request=None, **kwargs):
    if request is None:
        return
    limites.registrar_falha('login-usuario', _usuario(credentials))
    limites.registrar_falha('login-ip', limites.ip_do_pedido(request))


@receiver(user_logged_in)
def _zerar_contador(sender, request, user, **kwargs):
    limites.limpar('login-usuario', user.get_username())
