# vendas/views/painel.py
# Dashboard, indicadores e relatório geral da tornearia

from ._base import *
from ._base import _periodo_mes, _decimal_valor, _csv_response


@login_required
def dashboard(request):
    hoje = timezone.localdate()
    mes_atual = hoje.month
    ano_atual = hoje.year

    ordens_abertas = OrdemServico.objects.exclude(status__in=['ENTREGUE', 'CANCELADO'])
    faturamento_mes = OrdemServico.objects.filter(
        data_abertura__month=mes_atual,
        data_abertura__year=ano_atual,
        status__in=STATUS_FATURAMENTO_OS,
    ).aggregate(total=Sum('valor_total'), qtd=Count('id'))
    recebido_mes = Pagamento.objects.filter(
        data_pagamento__month=mes_atual,
        data_pagamento__year=ano_atual,
        status='PAGO',
    ).aggregate(total=Sum('valor'), qtd=Count('id'))
    pagamentos_pendentes = Pagamento.objects.filter(status='PENDENTE').aggregate(total=Sum('valor'), qtd=Count('id'))
    pagamentos_atrasados_qs = Pagamento.objects.filter(status='PENDENTE', data_vencimento__lt=hoje)
    pagamentos_atrasados = pagamentos_atrasados_qs.aggregate(total=Sum('valor'), qtd=Count('id'))
    a_receber = OrdemServico.objects.filter(status__in=['FINALIZADO', 'ENTREGUE']).exclude(status='CANCELADO')
    total_a_receber = sum((ordem.saldo_pendente for ordem in a_receber), Decimal('0.00'))
    produtividade = OrdemServico.objects.values('status').annotate(qtd=Count('id')).order_by('status')

    context = {
        'ordens_abertas': ordens_abertas.count(),
        'ordens_atrasadas': sum(1 for ordem in ordens_abertas if ordem.esta_atrasada),
        'faturamento_mes': faturamento_mes,
        'recebido_mes': recebido_mes,
        'pagamentos_pendentes': pagamentos_pendentes,
        'pagamentos_atrasados': pagamentos_atrasados,
        'total_a_receber': total_a_receber,
        'total_clientes': Cliente.objects.filter(ativo=True).count(),
        'total_veiculos': Veiculo.objects.filter(ativo=True).count(),
        'total_servicos': ServicoPeca.objects.filter(ativo=True).count(),
        'total_materiais': Material.objects.filter(ativo=True).count(),
        'proximas_ordens': ordens_abertas.select_related('cliente', 'servico').order_by('prazo_entrega', '-data_abertura')[:8],
        'ultimas_ordens': OrdemServico.objects.select_related('cliente', 'servico').order_by('-data_abertura')[:8],
        'produtividade': produtividade,
    }
    return render(request, 'vendas/dashboard.html', context)


def _indicadores_cadastros(inicio_mes, fim_mes):
    ordens_ids = OrdemServico.objects.filter(
        data_abertura__date__gte=inicio_mes,
        data_abertura__date__lte=fim_mes,
        status__in=STATUS_FATURAMENTO_OS,
    ).values_list('id', flat=True)

    pecas_map = {}
    for item in OrdemServicoItem.objects.filter(ordem_id__in=ordens_ids).select_related('servico'):
        dados = pecas_map.setdefault(item.servico_id, {
            'codigo': item.servico.codigo,
            'nome': item.servico.nome,
            'quantidade': Decimal('0.00'),
            'total': Decimal('0.00'),
            'ordens_ids': set(),
        })
        dados['quantidade'] += item.quantidade
        dados['total'] += item.subtotal
        dados['ordens_ids'].add(item.ordem_id)
    pecas_mais_vendidas = sorted(
        [{**dados, 'ordens': len(dados['ordens_ids'])} for dados in pecas_map.values()],
        key=lambda item: (item['quantidade'], item['total']),
        reverse=True,
    )[:15]

    materiais_map = {}
    for item in OrdemServicoMaterial.objects.filter(ordem_id__in=ordens_ids).select_related('material'):
        dados = materiais_map.setdefault(item.material_id, {
            'codigo': item.material.codigo,
            'nome': item.material.nome,
            'unidade': item.material.get_unidade_display(),
            'estoque_atual': item.material.estoque_atual,
            'estoque_minimo': item.material.estoque_minimo,
            'estoque_baixo': item.material.estoque_baixo,
            'quantidade': Decimal('0.00'),
            'total': Decimal('0.00'),
            'ordens_ids': set(),
        })
        dados['quantidade'] += item.quantidade
        dados['total'] += item.subtotal
        dados['ordens_ids'].add(item.ordem_id)
    materiais_mais_consumidos = sorted(
        [{**dados, 'ordens': len(dados['ordens_ids'])} for dados in materiais_map.values()],
        key=lambda item: (item['quantidade'], item['total']),
        reverse=True,
    )[:15]
    return pecas_mais_vendidas, materiais_mais_consumidos


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def indicadores_cadastros(request):
    hoje, mes_ref, inicio_mes, fim_mes = _periodo_mes(request.GET)
    pecas_mais_vendidas, materiais_mais_consumidos = _indicadores_cadastros(inicio_mes, fim_mes)
    return render(request, 'vendas/indicadores_cadastros.html', {
        'mes_ref': mes_ref,
        'inicio_mes': inicio_mes,
        'fim_mes': fim_mes,
        'pecas_mais_vendidas': pecas_mais_vendidas,
        'materiais_mais_consumidos': materiais_mais_consumidos,
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def relatorio_tornearia(request):
    hoje, mes_ref, inicio_mes, fim_mes = _periodo_mes(request.GET)

    totais = OrdemServico.objects.filter(status__in=STATUS_FATURAMENTO_OS).aggregate(
        faturamento=Sum('valor_total'),
        qtd_ordens=Count('id'),
        custo_material=Sum('custo_material'),
        custo_terceiros=Sum('custo_terceiros'),
    )
    pagamentos_mes = Pagamento.objects.select_related('ordem', 'ordem__cliente', 'ordem__veiculo').filter(
        Q(status='PAGO', data_pagamento__gte=inicio_mes, data_pagamento__lte=fim_mes)
        | Q(status__in=['PENDENTE', 'CANCELADO'], data_vencimento__gte=inicio_mes, data_vencimento__lte=fim_mes)
        | Q(status__in=['PENDENTE', 'CANCELADO'], data_vencimento__isnull=True, data_pagamento__gte=inicio_mes, data_pagamento__lte=fim_mes)
    )
    recebidos_mes = pagamentos_mes.filter(status='PAGO')
    pendentes_mes = pagamentos_mes.filter(status='PENDENTE').filter(Q(data_vencimento__gte=hoje) | Q(data_vencimento__isnull=True))
    atrasados_mes = pagamentos_mes.filter(status='PENDENTE', data_vencimento__lt=hoje)
    recebido = recebidos_mes.aggregate(total=Sum('valor'), qtd=Count('id'))
    pendente = pendentes_mes.aggregate(total=Sum('valor'), qtd=Count('id'))
    atrasado = atrasados_mes.aggregate(total=Sum('valor'), qtd=Count('id'))

    labels_forma = dict(Pagamento.FORMA_CHOICES)
    formas_pagamento = []
    for forma, label in labels_forma.items():
        base = pagamentos_mes.filter(forma_pagamento=forma)
        recebido_forma = base.filter(status='PAGO').aggregate(total=Sum('valor'), qtd=Count('id'))
        pendente_forma = base.filter(status='PENDENTE').filter(Q(data_vencimento__gte=hoje) | Q(data_vencimento__isnull=True)).aggregate(total=Sum('valor'), qtd=Count('id'))
        atrasado_forma = base.filter(status='PENDENTE', data_vencimento__lt=hoje).aggregate(total=Sum('valor'), qtd=Count('id'))
        total_forma = (recebido_forma['total'] or Decimal('0.00')) + (pendente_forma['total'] or Decimal('0.00')) + (atrasado_forma['total'] or Decimal('0.00'))
        if total_forma > Decimal('0.00'):
            formas_pagamento.append({
                'forma': label,
                'recebido': recebido_forma['total'] or Decimal('0.00'),
                'pendente': pendente_forma['total'] or Decimal('0.00'),
                'atrasado': atrasado_forma['total'] or Decimal('0.00'),
                'qtd': (recebido_forma['qtd'] or 0) + (pendente_forma['qtd'] or 0) + (atrasado_forma['qtd'] or 0),
                'total': total_forma,
            })

    clientes_financeiro = []
    clientes_ids = pagamentos_mes.values_list('ordem__cliente_id', flat=True).distinct()
    for cliente in Cliente.objects.filter(pk__in=clientes_ids).order_by('nome'):
        base = pagamentos_mes.filter(ordem__cliente=cliente)
        recebido_cliente = base.filter(status='PAGO').aggregate(total=Sum('valor'), qtd=Count('id'))
        pendente_cliente = base.filter(status='PENDENTE').filter(Q(data_vencimento__gte=hoje) | Q(data_vencimento__isnull=True)).aggregate(total=Sum('valor'), qtd=Count('id'))
        atrasado_cliente = base.filter(status='PENDENTE', data_vencimento__lt=hoje).aggregate(total=Sum('valor'), qtd=Count('id'))
        total_cliente = (recebido_cliente['total'] or Decimal('0.00')) + (pendente_cliente['total'] or Decimal('0.00')) + (atrasado_cliente['total'] or Decimal('0.00'))
        clientes_financeiro.append({
            'cliente': cliente,
            'recebido': recebido_cliente['total'] or Decimal('0.00'),
            'pendente': pendente_cliente['total'] or Decimal('0.00'),
            'atrasado': atrasado_cliente['total'] or Decimal('0.00'),
            'qtd': (recebido_cliente['qtd'] or 0) + (pendente_cliente['qtd'] or 0) + (atrasado_cliente['qtd'] or 0),
            'total': total_cliente,
        })
    clientes_financeiro = sorted(clientes_financeiro, key=lambda item: item['total'], reverse=True)
    status_resumo = OrdemServico.objects.values('status').annotate(qtd=Count('id'), total=Sum('valor_total')).order_by('status')
    clientes_ranking = Cliente.objects.annotate(
        qtd_ordens=Count('ordens', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
        total=Sum('ordens__valor_total', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
    ).order_by('-total')[:15]
    servicos_ranking = ServicoPeca.objects.annotate(
        qtd_ordens=Count('ordens', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
        total=Sum('ordens__valor_total', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
    ).order_by('-qtd_ordens')[:15]
    veiculos_ranking = Veiculo.objects.annotate(
        qtd_ordens=Count('ordens', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
        total=Sum('ordens__valor_total', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
    ).filter(qtd_ordens__gt=0).select_related('cliente').order_by('-total')[:15]
    clientes_retorno = Cliente.objects.annotate(
        qtd_veiculos=Count('veiculos', distinct=True),
        qtd_ordens=Count('ordens', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
        total=Sum('ordens__valor_total', filter=Q(ordens__status__in=STATUS_FATURAMENTO_OS)),
    ).filter(qtd_ordens__gt=1).order_by('-qtd_ordens', '-total')[:15]
    abertas = OrdemServico.objects.exclude(status__in=['ENTREGUE', 'CANCELADO']).select_related('cliente', 'veiculo', 'servico')
    return render(request, 'vendas/relatorio_tornearia.html', {
        'totais': totais,
        'recebido': recebido,
        'pendente': pendente,
        'atrasado': atrasado,
        'mes_ref': mes_ref,
        'inicio_mes': inicio_mes,
        'fim_mes': fim_mes,
        'pagamentos_mes': pagamentos_mes.order_by('-data_pagamento', '-id')[:20],
        'formas_pagamento': formas_pagamento,
        'clientes_financeiro': clientes_financeiro[:20],
        'status_resumo': status_resumo,
        'clientes_ranking': clientes_ranking,
        'servicos_ranking': servicos_ranking,
        'veiculos_ranking': veiculos_ranking,
        'clientes_retorno': clientes_retorno,
        'abertas': abertas,
    })
