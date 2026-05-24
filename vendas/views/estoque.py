# vendas/views/estoque.py
# Materiais: movimentações, estoque baixo, relatório e PDF de estoque

from ._base import *


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def material_entrada(request, pk):
    material = get_object_or_404(Material, pk=pk, ativo=True)
    if request.method == 'POST':
        quantidade = _decimal_post(request, 'quantidade')
        valor_unitario = _decimal_post(request, 'valor_unitario')
        if quantidade <= Decimal('0.00'):
            messages.error(request, 'Informe uma quantidade maior que zero.')
            return redirect('material_entrada', pk=material.pk)
        with transaction.atomic():
            material = Material.objects.select_for_update().get(pk=pk)
            estoque_anterior = material.estoque_atual
            material.estoque_atual += quantidade
            if valor_unitario > Decimal('0.00'):
                material.valor_unitario = valor_unitario
            material.save(update_fields=['estoque_atual', 'valor_unitario'])
            MovimentacaoMaterial.objects.create(
                material=material, tipo='ENTRADA', quantidade=quantidade,
                valor_unitario=material.valor_unitario,
                estoque_anterior=estoque_anterior, estoque_posterior=material.estoque_atual,
                observacao=request.POST.get('observacao', ''), usuario=request.user,
            )
        messages.success(request, f'Entrada registrada para {material.nome}.')
        return redirect('material_lista')
    return render(request, 'vendas/material_movimento_form.html', {
        'titulo': 'Entrada de Material', 'material': material, 'tipo': 'entrada',
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def material_ajuste(request, pk):
    material = get_object_or_404(Material, pk=pk, ativo=True)
    if request.method == 'POST':
        novo_estoque = _decimal_post(request, 'estoque_atual')
        if novo_estoque < Decimal('0.00'):
            messages.error(request, 'O estoque não pode ficar negativo.')
            return redirect('material_ajuste', pk=material.pk)
        with transaction.atomic():
            material = Material.objects.select_for_update().get(pk=pk)
            estoque_anterior = material.estoque_atual
            diferenca = novo_estoque - estoque_anterior
            material.estoque_atual = novo_estoque
            material.save(update_fields=['estoque_atual'])
            MovimentacaoMaterial.objects.create(
                material=material, tipo='AJUSTE', quantidade=diferenca,
                valor_unitario=material.valor_unitario,
                estoque_anterior=estoque_anterior, estoque_posterior=material.estoque_atual,
                observacao=request.POST.get('observacao', ''), usuario=request.user,
            )
        messages.success(request, f'Estoque de {material.nome} ajustado com sucesso.')
        return redirect('material_lista')
    return render(request, 'vendas/material_movimento_form.html', {
        'titulo': 'Ajuste de Estoque', 'material': material, 'tipo': 'ajuste',
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def material_movimentacoes(request):
    movimentacoes = MovimentacaoMaterial.objects.select_related('material', 'ordem', 'usuario').order_by('-data')
    material_id = request.GET.get('material') or ''
    tipo = request.GET.get('tipo') or ''
    if material_id:
        movimentacoes = movimentacoes.filter(material_id=material_id)
    if tipo:
        movimentacoes = movimentacoes.filter(tipo=tipo)
    page = Paginator(movimentacoes, 30).get_page(request.GET.get('page'))
    return render(request, 'vendas/material_movimentacoes.html', {
        'page': page,
        'materiais': Material.objects.filter(ativo=True).order_by('nome'),
        'tipo_choices': MovimentacaoMaterial.TIPO_CHOICES,
        'filtros': request.GET,
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def material_estoque_baixo(request):
    materiais = Material.objects.filter(ativo=True, estoque_minimo__gt=0, estoque_atual__lte=F('estoque_minimo')).order_by('estoque_atual', 'nome')
    return render(request, 'vendas/material_estoque_baixo.html', {'materiais': materiais})


def _relatorio_estoque_context(params):
    hoje = timezone.localdate()
    mes_ref = params.get('mes') or hoje.strftime('%Y-%m')
    if not re.match(r'^\d{4}-\d{2}$', mes_ref):
        mes_ref = hoje.strftime('%Y-%m')
    ano, mes_numero = [int(parte) for parte in mes_ref.split('-')]
    inicio_mes = date(ano, mes_numero, 1)
    fim_mes = date(ano + 1, 1, 1) - timedelta(days=1) if mes_numero == 12 else date(ano, mes_numero + 1, 1) - timedelta(days=1)

    material_id = params.get('material') or ''
    tipo = params.get('tipo') or ''
    estoque_baixo = params.get('estoque_baixo') == '1'

    movimentacoes = MovimentacaoMaterial.objects.select_related(
        'material', 'ordem', 'usuario'
    ).filter(data__date__gte=inicio_mes, data__date__lte=fim_mes).order_by('-data', '-id')

    if material_id:
        movimentacoes = movimentacoes.filter(material_id=material_id)
    if tipo:
        movimentacoes = movimentacoes.filter(tipo=tipo)
    if estoque_baixo:
        movimentacoes = movimentacoes.filter(
            material__estoque_minimo__gt=0,
            material__estoque_atual__lte=F('material__estoque_minimo'),
        )

    movimentacoes_lista = list(movimentacoes)
    materiais_estoque = list(Material.objects.filter(ativo=True))
    valor_total_estoque = sum((m.estoque_atual * m.valor_unitario for m in materiais_estoque), Decimal('0.00'))
    materiais_baixo_qtd = sum(1 for m in materiais_estoque if m.estoque_baixo)

    resumo_tipos = {}
    for tipo_codigo, tipo_label in MovimentacaoMaterial.TIPO_CHOICES:
        itens = [mov for mov in movimentacoes_lista if mov.tipo == tipo_codigo]
        resumo_tipos[tipo_codigo] = {
            'label': tipo_label,
            'quantidade': sum((abs(mov.quantidade) for mov in itens), Decimal('0.00')),
            'valor': sum((mov.valor_movimentacao for mov in itens), Decimal('0.00')),
            'qtd': len(itens),
        }

    return {
        'mes_ref': mes_ref, 'inicio_mes': inicio_mes, 'fim_mes': fim_mes,
        'material_sel': material_id, 'tipo_sel': tipo, 'estoque_baixo_sel': estoque_baixo,
        'materiais': Material.objects.filter(ativo=True).order_by('nome'),
        'tipo_choices': MovimentacaoMaterial.TIPO_CHOICES,
        'movimentacoes': movimentacoes_lista,
        'valor_total_estoque': valor_total_estoque,
        'valor_total_movimentado': sum((mov.valor_movimentacao for mov in movimentacoes_lista), Decimal('0.00')),
        'materiais_movimentados': len({mov.material_id for mov in movimentacoes_lista}),
        'materiais_baixo_qtd': materiais_baixo_qtd,
        'resumo_tipos': resumo_tipos,
    }


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def relatorio_estoque(request):
    context = _relatorio_estoque_context(request.GET)
    context['page'] = Paginator(context['movimentacoes'], 30).get_page(request.GET.get('page'))
    return render(request, 'vendas/relatorio_estoque.html', context)


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def relatorio_estoque_pdf(request):
    from ..estoque_pdf import gerar_relatorio_estoque_pdf
    pdf = gerar_relatorio_estoque_pdf(_relatorio_estoque_context(request.GET))
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="relatorio_estoque.pdf"'
    return response
