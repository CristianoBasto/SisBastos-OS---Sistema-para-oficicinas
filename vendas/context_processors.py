def perfis_usuario(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}

    grupos = set(user.groups.values_list('name', flat=True))
    return {
        'perfil_gerente': user.is_superuser or 'Gerente' in grupos,
        'perfil_financeiro': 'Financeiro' in grupos,
        'perfil_producao': 'Produção' in grupos,
    }
