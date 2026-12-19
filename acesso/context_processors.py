from usuarios.papeis import eh_administrador


def alertas_liberacao(request):
    """Administrador: liberações vencendo em até 5 dias (contador no menu).
    Professor: a própria liberação e, faltando 5 dias ou menos, o aviso no canto superior."""
    user = getattr(request, 'user', None)
    if not (user and user.is_authenticated):
        return {}
    extra = _aviso_login(request)
    if eh_administrador(user):
        from .services import alertas_vencimento
        alertas = alertas_vencimento()
        return {'alertas_liberacao': alertas, 'total_alertas_liberacao': len(alertas),
                'tem_alerta_1dia': any(a['alerta'] == '1dia' for a in alertas), **extra}
    if user.tipo_usuario == 'PROFESSOR':
        from .models import AVISO_DIAS
        from .services import obter
        lib = obter(user)
        dias = lib.dias_restantes()
        return {'minha_liberacao': lib,
                'aviso_vencimento': {'dias': dias, 'expira_em': lib.expira_em}
                if dias is not None and dias <= AVISO_DIAS else None, **extra}
    return extra


def _aviso_login(request):
    """Aviso do login (guardado em acesso/sinais.py): sai da sessão na primeira página HTML mostrada."""
    if request.method != 'GET' or 'application/json' in request.headers.get('accept', '') \
            or request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return {}
    session = getattr(request, 'session', None)
    aviso = session.pop('aviso_acesso', None) if session is not None else None
    if not aviso:
        return {}
    import datetime
    aviso = dict(aviso)
    aviso['ate'] = datetime.date.fromisoformat(aviso['ate'])
    for item in aviso.get('itens', []):
        item['ate'] = datetime.date.fromisoformat(item['ate'])
    return {'aviso_login': aviso}
