from usuarios.papeis import eh_administrador


def alertas_liberacao(request):
    """Administrador: liberações vencendo em até 5 dias (contador no menu).
    Professor: a própria liberação e, faltando 5 dias ou menos, o aviso no canto superior."""
    user = getattr(request, 'user', None)
    if not (user and user.is_authenticated):
        return {}
    if eh_administrador(user):
        from .services import alertas_vencimento
        alertas = alertas_vencimento()
        return {'alertas_liberacao': alertas, 'total_alertas_liberacao': len(alertas),
                'tem_alerta_1dia': any(a['alerta'] == '1dia' for a in alertas)}
    if user.tipo_usuario == 'PROFESSOR':
        from .models import AVISO_DIAS
        from .services import obter
        lib = obter(user)
        dias = lib.dias_restantes()
        return {'minha_liberacao': lib,
                'aviso_vencimento': {'dias': dias, 'expira_em': lib.expira_em}
                if dias is not None and dias <= AVISO_DIAS else None}
    return {}
