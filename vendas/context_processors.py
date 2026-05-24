from django.db import models


def perfis_usuario(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}

    grupos = set(user.groups.values_list('name', flat=True))
    perfil_gerente = user.is_superuser or 'Gerente' in grupos
    perfil_financeiro = 'Financeiro' in grupos
    perfil_producao = 'Mecânico' in grupos
    contexto = {
        'perfil_gerente': perfil_gerente,
        'perfil_financeiro': perfil_financeiro,
        'perfil_producao': perfil_producao,
    }
    if perfil_gerente or perfil_producao:
        from .models import Material

        materiais_alerta = Material.objects.filter(
            ativo=True,
            estoque_minimo__gt=0,
            estoque_atual__lte=models.F('estoque_minimo'),
        ).order_by('estoque_atual', 'nome')
        contexto.update({
            'estoque_alerta_qtd': materiais_alerta.count(),
            'estoque_alerta_materiais': materiais_alerta[:5],
        })
    else:
        contexto.update({
            'estoque_alerta_qtd': 0,
            'estoque_alerta_materiais': [],
        })
    return contexto
