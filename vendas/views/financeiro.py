# vendas/views/financeiro.py
# Faturamento, pagamentos, recibo, contas a receber e relatórios financeiros

from ._base import *
from ._base import _decimal_post, _decimal_valor, _csv_response
from .execucao import _dividir_valor_parcelas
# ─── Faturamento ─────────────────────────────────────────────────────────────

@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def faturamento_lista(request):
    faturamentos = OrdemFaturamento.objects.select_related('ordem', 'ordem__cliente', 'usuario_gerou').order_by('-data_geracao')
    ordens_prontas = OrdemServico.objects.filter(
        status__in=['FINALIZADO', 'ENTREGUE']
    ).exclude(
        faturamentos__status__in=['PENDENTE_NF', 'NF_EMITIDA']
    ).select_related('cliente', 'servico').order_by('-data_abertura')[:20]
    status = request.GET.get('status') or ''
    cliente_id = request.GET.get('cliente') or ''
    mes = request.GET.get('mes') or ''
    if status:
        faturamentos = faturamentos.filter(status=status)
    if cliente_id:
        faturamentos = faturamentos.filter(ordem__cliente_id=cliente_id)
    if mes and re.match(r'^\d{4}-\d{2}$', mes):
        ano, mes_numero = mes.split('-')
        faturamentos = faturamentos.filter(data_geracao__year=int(ano), data_geracao__month=int(mes_numero))
    page = Paginator(faturamentos, 30).get_page(request.GET.get('page'))
    return render(request, 'vendas/faturamento_lista.html', {
        'page': page,
        'ordens_prontas': ordens_prontas,
        'status_choices': OrdemFaturamento.STATUS_CHOICES,
        'clientes': Cliente.objects.filter(ordens__faturamentos__isnull=False).distinct().order_by('nome'),
        'filtros': request.GET,
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def faturamento_gerar(request, ordem_pk):
    ordem = get_object_or_404(OrdemServico.objects.select_related('cliente', 'servico'), pk=ordem_pk)
    if ordem.status not in ['FINALIZADO', 'ENTREGUE']:
        messages.warning(request, f'A OS #{ordem.numero} precisa estar finalizada ou entregue para gerar ordem de faturamento.')
        return redirect('ordem_detalhe', pk=ordem.pk)
    if ordem.faturamentos.exclude(status='CANCELADA').exists():
        messages.warning(request, f'A OS #{ordem.numero} já possui ordem de faturamento ativa.')
        return redirect('ordem_detalhe', pk=ordem.pk)
    faturamento = OrdemFaturamento.objects.create(
        ordem=ordem,
        valor=ordem.valor_total,
        forma_pagamento=ordem.forma_pagamento_orcamento,
        parcelas=ordem.parcelas_orcamento,
        observacao_fiscal=request.POST.get('observacao_fiscal', '') if request.method == 'POST' else '',
        usuario_gerou=request.user,
    )
    registrar_atividade(
        ordem, request.user, 'FATURAMENTO_GERADO',
        f'Ordem de faturamento #{faturamento.numero} gerada no valor de R$ {faturamento.valor}.',
    )
    messages.success(request, f'Ordem de faturamento #{faturamento.numero} gerada com sucesso.')
    return redirect('faturamento_editar', pk=faturamento.pk)


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def faturamento_editar(request, pk):
    faturamento = get_object_or_404(
        OrdemFaturamento.objects.select_related('ordem', 'ordem__cliente', 'ordem__servico'), pk=pk,
    )
    status_anterior = faturamento.status
    nf_anterior = faturamento.numero_nota_fiscal
    if request.method == 'POST':
        faturamento.status = request.POST.get('status', 'PENDENTE_NF')
        faturamento.valor = _decimal_post(request, 'valor')
        faturamento.forma_pagamento = request.POST.get('forma_pagamento', 'A_VISTA')
        faturamento.parcelas = int(request.POST.get('parcelas') or 1)
        faturamento.observacao_fiscal = request.POST.get('observacao_fiscal', '')
        faturamento.numero_nota_fiscal = request.POST.get('numero_nota_fiscal', '').strip()
        if faturamento.numero_nota_fiscal:
            faturamento.status = 'NF_EMITIDA'
        faturamento.data_emissao_nota = request.POST.get('data_emissao_nota') or None
        if request.FILES.get('arquivo_nota_fiscal'):
            faturamento.arquivo_nota_fiscal = request.FILES['arquivo_nota_fiscal']
        if faturamento.status == 'NF_EMITIDA':
            faturamento.usuario_emitou_nf = request.user
        faturamento.save()
        if faturamento.status == 'NF_EMITIDA' and (status_anterior != 'NF_EMITIDA' or nf_anterior != faturamento.numero_nota_fiscal):
            registrar_atividade(
                faturamento.ordem, request.user, 'NF_INFORMADA',
                f'NF {faturamento.numero_nota_fiscal or "-"} informada na ordem de faturamento #{faturamento.numero}.',
            )
        elif faturamento.status == 'CANCELADA' and status_anterior != 'CANCELADA':
            registrar_atividade(
                faturamento.ordem, request.user, 'FATURAMENTO_CANCELADO',
                f'Ordem de faturamento #{faturamento.numero} cancelada.',
            )
        else:
            registrar_atividade(
                faturamento.ordem, request.user, 'FATURAMENTO_EDITADO',
                f'Ordem de faturamento #{faturamento.numero} atualizada.',
            )
        messages.success(request, f'Ordem de faturamento #{faturamento.numero} atualizada com sucesso.')
        return redirect('ordem_detalhe', pk=faturamento.ordem.pk)
    return render(request, 'vendas/faturamento_form.html', {
        'faturamento': faturamento,
        'status_choices': OrdemFaturamento.STATUS_CHOICES,
        'forma_choices': OrdemServico.FORMA_ORCAMENTO_CHOICES,
        'parcelas_opcoes': range(1, 4),
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def faturamento_pdf(request, pk):
    from ..faturamento_pdf import gerar_ordem_faturamento_pdf
    faturamento = get_object_or_404(
        OrdemFaturamento.objects.select_related('ordem', 'ordem__cliente', 'ordem__servico', 'usuario_gerou'), pk=pk,
    )
    pdf = gerar_ordem_faturamento_pdf(faturamento)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="ordem_faturamento_{faturamento.numero}.pdf"'
    return response


# ─── Pagamentos ──────────────────────────────────────────────────────────────

def _pagamentos_filtrados(params):
    pagamentos = Pagamento.objects.select_related('ordem', 'ordem__cliente').order_by('-data_pagamento', '-id')
    cliente_id = params.get('cliente') or ''
    status = params.get('status') or ''
    forma = params.get('forma_pagamento') or ''
    mes = params.get('mes') or ''
    if cliente_id:
        pagamentos = pagamentos.filter(ordem__cliente_id=cliente_id)
    if status:
        pagamentos = pagamentos.filter(status=status)
    if forma:
        pagamentos = pagamentos.filter(forma_pagamento=forma)
    if mes and re.match(r'^\d{4}-\d{2}$', mes):
        ano, mes_numero = mes.split('-')
        pagamentos = pagamentos.filter(data_pagamento__year=int(ano), data_pagamento__month=int(mes_numero))
    return pagamentos


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_novo(request, ordem_pk=None, faturamento_pk=None):
    status_prontos_pagamento = ['FINALIZADO', 'ENTREGUE']
    faturamento_origem = None
    pagamento_inicial = {}
    titulo = 'Novo Pagamento'
    redirect_pagamento = None

    if not faturamento_pk:
        messages.info(request, 'Para gerar pagamento, selecione uma ordem de faturamento.')
        return redirect('faturamento_lista')

    faturamento_origem = get_object_or_404(
        OrdemFaturamento.objects.select_related('ordem', 'ordem__cliente'), pk=faturamento_pk,
    )
    ordem_pk = faturamento_origem.ordem_id
    titulo = f'Gerar Pagamento da OF #{faturamento_origem.numero}'
    redirect_pagamento = 'pagamento_faturamento_novo'
    pagamento_inicial = {
        'valor': faturamento_origem.valor,
        'forma_pagamento': faturamento_origem.forma_pagamento if faturamento_origem.forma_pagamento != 'A_VISTA' else 'PIX',
        'parcelas': faturamento_origem.parcelas,
        'nota_fiscal_emitida': faturamento_origem.status == 'NF_EMITIDA',
        'numero_nota_fiscal': faturamento_origem.numero_nota_fiscal,
        'data_emissao_nota': faturamento_origem.data_emissao_nota,
        'observacoes': f'Pagamento gerado a partir da OF #{faturamento_origem.numero}.',
    }
    if pagamento_inicial['forma_pagamento'] not in dict(Pagamento.FORMA_CHOICES):
        pagamento_inicial['forma_pagamento'] = 'PIX'

    ordens = [
        ordem for ordem in OrdemServico.objects.filter(status__in=status_prontos_pagamento).select_related('cliente').order_by('-data_abertura')
        if not ordem.pagamento_quitado and not ordem.pagamentos.filter(status='PENDENTE').exists()
    ]
    ordem_inicial = get_object_or_404(OrdemServico, pk=ordem_pk) if ordem_pk else None
    if faturamento_origem:
        ordens = [ordem_inicial] if ordem_inicial else []
        if faturamento_origem.status == 'CANCELADA':
            messages.warning(request, f'A OF #{faturamento_origem.numero} está cancelada e não pode gerar pagamento.')
            return redirect('faturamento_lista')

    if ordem_inicial and ordem_inicial.status not in status_prontos_pagamento:
        messages.warning(request, f'A OS #{ordem_inicial.numero} precisa estar finalizada ou entregue para gerar pagamento.')
        return redirect('ordem_detalhe', pk=ordem_inicial.pk)
    if ordem_inicial and ordem_inicial.pagamento_quitado:
        messages.warning(request, f'A OS #{ordem_inicial.numero} já está quitada.')
        return redirect('ordem_detalhe', pk=ordem_inicial.pk)
    if ordem_inicial and ordem_inicial.pagamentos.filter(status='PENDENTE').exists():
        messages.warning(request, f'A OS #{ordem_inicial.numero} já possui pagamento pendente. Edite ou exclua esse pagamento antes de gerar outro.')
        return redirect('ordem_detalhe', pk=ordem_inicial.pk)

    if request.method == 'POST':
        ordem = get_object_or_404(OrdemServico, pk=request.POST['ordem'])
        if ordem.status not in status_prontos_pagamento:
            messages.warning(request, f'A OS #{ordem.numero} precisa estar finalizada ou entregue para gerar pagamento.')
            return redirect('ordem_detalhe', pk=ordem.pk)
        if ordem.pagamento_quitado:
            messages.warning(request, f'A OS #{ordem.numero} já está quitada.')
            return redirect('ordem_detalhe', pk=ordem.pk)
        if ordem.pagamentos.filter(status='PENDENTE').exists():
            messages.warning(request, f'A OS #{ordem.numero} já possui pagamento pendente. Edite ou exclua esse pagamento antes de gerar outro.')
            return redirect('ordem_detalhe', pk=ordem.pk)

        forma_pagamento = request.POST.get('forma_pagamento', 'PIX')
        parcelas = int(request.POST.get('parcelas') or 1)
        if forma_pagamento not in ['CARTAO', 'BOLETO']:
            parcelas = 1
        parcelas = max(1, min(parcelas, 3))
        gerar_parcelas_boleto = bool(faturamento_origem and forma_pagamento == 'BOLETO' and parcelas > 1)

        valor = _decimal_post(request, 'valor')
        if valor <= Decimal('0.00'):
            messages.error(request, 'Informe um valor de pagamento maior que zero.')
            if redirect_pagamento:
                return redirect(redirect_pagamento, faturamento_pk=faturamento_origem.pk)
            return redirect('pagamento_ordem_novo', ordem_pk=ordem.pk)
        if valor > ordem.saldo_pendente:
            messages.error(request, f'O valor informado excede o saldo pendente da OS #{ordem.numero}.')
            if redirect_pagamento:
                return redirect(redirect_pagamento, faturamento_pk=faturamento_origem.pk)
            return redirect('pagamento_ordem_novo', ordem_pk=ordem.pk)

        vencimentos_parcelas = []
        if gerar_parcelas_boleto:
            for numero_parcela in range(1, parcelas + 1):
                vencimento = request.POST.get(f'parcela_vencimento_{numero_parcela}')
                if not vencimento:
                    messages.error(request, f'Informe o vencimento da parcela {numero_parcela}/{parcelas}.')
                    return redirect(redirect_pagamento, faturamento_pk=faturamento_origem.pk)
                vencimentos_parcelas.append(vencimento)

        pagamentos_criados = []
        valores_parcelas = _dividir_valor_parcelas(valor, parcelas) if gerar_parcelas_boleto else [valor]
        for indice, valor_parcela in enumerate(valores_parcelas, start=1):
            observacoes = request.POST.get('observacoes', '')
            if gerar_parcelas_boleto:
                observacoes = f'{observacoes}\nParcela {indice}/{parcelas} da OF #{faturamento_origem.numero}.'.strip()
            pagamento = Pagamento(
                ordem=ordem,
                data_pagamento=request.POST.get('data_pagamento') or timezone.localdate(),
                data_vencimento=vencimentos_parcelas[indice - 1] if gerar_parcelas_boleto else request.POST.get('data_vencimento') or None,
                forma_pagamento=forma_pagamento,
                parcelas=parcelas,
                valor=valor_parcela,
                status=request.POST.get('status', 'PENDENTE' if gerar_parcelas_boleto else 'PAGO'),
                nota_fiscal_emitida=request.POST.get('nota_fiscal_emitida') == 'on',
                numero_nota_fiscal=request.POST.get('numero_nota_fiscal', ''),
                data_emissao_nota=request.POST.get('data_emissao_nota') or None,
                data_ultimo_contato=request.POST.get('data_ultimo_contato') or None,
                observacao_cobranca=request.POST.get('observacao_cobranca', ''),
                observacoes=observacoes,
            )
            if not gerar_parcelas_boleto and request.FILES.get('comprovante'):
                pagamento.comprovante = request.FILES['comprovante']
            if request.FILES.get('arquivo_nota_fiscal'):
                pagamento.arquivo_nota_fiscal = request.FILES['arquivo_nota_fiscal']
            pagamento.save()
            pagamentos_criados.append(pagamento)

        if gerar_parcelas_boleto:
            registrar_atividade(
                ordem, request.user, 'PAGAMENTO_GERADO',
                f'{parcelas} parcelas de boleto geradas a partir da OF #{faturamento_origem.numero}, total R$ {valor}.',
                pagamentos_criados[0],
            )
            messages.success(request, f'{parcelas} parcelas de boleto registradas na OS #{ordem.numero}.')
        else:
            pagamento = pagamentos_criados[0]
            registrar_atividade(
                ordem, request.user, 'PAGAMENTO_GERADO',
                f'Pagamento de R$ {pagamento.valor} gerado como {pagamento.get_status_display()} ({pagamento.get_forma_pagamento_display()}).',
                pagamento,
            )
            messages.success(request, f'Pagamento de R$ {pagamento.valor} registrado na OS #{ordem.numero}.')
        return redirect('ordem_detalhe', pk=ordem.pk)

    boleto_parcelado = bool(
        faturamento_origem
        and pagamento_inicial.get('forma_pagamento') == 'BOLETO'
        and int(pagamento_inicial.get('parcelas') or 1) > 1
    )
    parcelas_vencimentos = [timezone.localdate() + timedelta(days=30 * i) for i in range(3)]
    return render(request, 'vendas/pagamento_form.html', {
        'titulo': titulo, 'ordens': ordens, 'ordem_inicial': ordem_inicial,
        'faturamento_origem': faturamento_origem, 'pagamento_inicial': pagamento_inicial,
        'boleto_parcelado': boleto_parcelado, 'parcelas_vencimentos': parcelas_vencimentos,
        'hoje': timezone.localdate(), 'status_choices': Pagamento.STATUS_CHOICES,
        'forma_choices': Pagamento.FORMA_CHOICES, 'parcelas_opcoes': range(1, 4),
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_editar(request, pk):
    pagamento = get_object_or_404(Pagamento.objects.select_related('ordem', 'ordem__cliente'), pk=pk)
    if pagamento.status == 'PAGO':
        messages.error(request, 'Pagamentos com status Pago não podem ser editados.')
        return redirect('ordem_detalhe', pk=pagamento.ordem.pk)
    ...
    pagamento = get_object_or_404(Pagamento.objects.select_related('ordem', 'ordem__cliente'), pk=pk)
    if request.method == 'POST':
        forma_pagamento = request.POST.get('forma_pagamento', 'PIX')
        parcelas = int(request.POST.get('parcelas') or 1)
        if forma_pagamento not in ['CARTAO', 'BOLETO']:
            parcelas = 1
        parcelas = max(1, min(parcelas, 3))
        valor = _decimal_post(request, 'valor')
        status = request.POST.get('status', 'PAGO')
        if valor <= Decimal('0.00'):
            messages.error(request, 'Informe um valor de pagamento maior que zero.')
            return redirect('pagamento_editar', pk=pagamento.pk)
        outros_pagos = pagamento.ordem.pagamentos.filter(status='PAGO').exclude(pk=pagamento.pk).aggregate(
            total=Sum('valor')
        )['total'] or Decimal('0.00')
        limite = pagamento.ordem.valor_total - outros_pagos
        if status != 'CANCELADO' and valor > limite:
            messages.error(request, f'O valor informado excede o saldo disponível da OS #{pagamento.ordem.numero}.')
            return redirect('pagamento_editar', pk=pagamento.pk)
        pagamento.data_pagamento = request.POST.get('data_pagamento') or timezone.localdate()
        pagamento.data_vencimento = request.POST.get('data_vencimento') or None
        pagamento.forma_pagamento = forma_pagamento
        pagamento.parcelas = parcelas
        pagamento.valor = valor
        pagamento.status = status
        pagamento.nota_fiscal_emitida = request.POST.get('nota_fiscal_emitida') == 'on'
        pagamento.numero_nota_fiscal = request.POST.get('numero_nota_fiscal', '')
        pagamento.data_emissao_nota = request.POST.get('data_emissao_nota') or None
        pagamento.data_ultimo_contato = request.POST.get('data_ultimo_contato') or None
        pagamento.observacao_cobranca = request.POST.get('observacao_cobranca', '')
        pagamento.observacoes = request.POST.get('observacoes', '')
        if request.FILES.get('comprovante'):
            pagamento.comprovante = request.FILES['comprovante']
        if request.FILES.get('arquivo_nota_fiscal'):
            pagamento.arquivo_nota_fiscal = request.FILES['arquivo_nota_fiscal']
        pagamento.save()
        registrar_atividade(
            pagamento.ordem, request.user, 'PAGAMENTO_EDITADO',
            f'Pagamento atualizado para R$ {pagamento.valor}, status {pagamento.get_status_display()} ({pagamento.get_forma_pagamento_display()}).',
            pagamento,
        )
        messages.success(request, f'Pagamento da OS #{pagamento.ordem.numero} atualizado com sucesso.')
        return redirect('ordem_detalhe', pk=pagamento.ordem.pk)
    return render(request, 'vendas/pagamento_form.html', {
        'titulo': 'Editar Pagamento', 'obj': pagamento,
        'ordem_inicial': pagamento.ordem, 'hoje': timezone.localdate(),
        'status_choices': Pagamento.STATUS_CHOICES,
        'forma_choices': Pagamento.FORMA_CHOICES,
        'parcelas_opcoes': range(1, 4),
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_excluir(request, pk):
    pagamento = get_object_or_404(Pagamento.objects.select_related('ordem', 'ordem__cliente'), pk=pk)
    ordem_pk = pagamento.ordem.pk
    if request.method == 'POST':
        numero = pagamento.ordem.numero
        ordem = pagamento.ordem
        descricao = f'Pagamento de R$ {pagamento.valor} excluído.'
        pagamento.delete()
        registrar_atividade(ordem, request.user, 'PAGAMENTO_EXCLUIDO', descricao)
        messages.success(request, f'Pagamento da OS #{numero} excluído com sucesso.')
        return redirect('ordem_detalhe', pk=ordem_pk)
    return render(request, 'vendas/pagamento_confirmar_exclusao.html', {'pagamento': pagamento})


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_lista(request):
    pagamentos = _pagamentos_filtrados(request.GET)
    page = Paginator(pagamentos, 30).get_page(request.GET.get('page'))
    total_filtrado = pagamentos.aggregate(total=Sum('valor'), qtd=Count('id'))
    clientes = Cliente.objects.filter(ordens__pagamentos__isnull=False).distinct().order_by('nome')
    return render(request, 'vendas/pagamento_lista.html', {
        'page': page, 'clientes': clientes,
        'status_choices': Pagamento.STATUS_CHOICES,
        'forma_choices': Pagamento.FORMA_CHOICES,
        'filtros': request.GET, 'total_filtrado': total_filtrado,
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def financeiro_receber(request):
    hoje = timezone.localdate()
    pagamentos = Pagamento.objects.select_related('ordem', 'ordem__cliente').filter(status='PENDENTE').order_by('data_vencimento', 'ordem__numero')
    atrasados = pagamentos.filter(data_vencimento__lt=hoje)
    vencem_hoje = pagamentos.filter(data_vencimento=hoje)
    proximos = pagamentos.filter(data_vencimento__gt=hoje)
    faturamentos_a_receber = [
        fat for fat in OrdemFaturamento.objects.exclude(status='CANCELADA').select_related('ordem', 'ordem__cliente').order_by('-data_geracao')
        if fat.ordem.saldo_pendente > Decimal('0.00') and not fat.ordem.pagamento_pendente_registrado
    ]
    return render(request, 'vendas/financeiro_receber.html', {
        'hoje': hoje, 'pagamentos': pagamentos,
        'atrasados': atrasados, 'vencem_hoje': vencem_hoje, 'proximos': proximos,
        'faturamentos_a_receber': faturamentos_a_receber,
        'total_pendente': pagamentos.aggregate(total=Sum('valor'))['total'] or Decimal('0.00'),
        'total_atrasado': atrasados.aggregate(total=Sum('valor'))['total'] or Decimal('0.00'),
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_relatorio_pdf(request):
    from ..pagamentos_pdf import gerar_relatorio_pagamentos_pdf
    pagamentos = list(_pagamentos_filtrados(request.GET))
    pdf = gerar_relatorio_pagamentos_pdf(pagamentos, request.GET)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="relatorio_pagamentos.pdf"'
    return response

@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_recibo_pdf(request, pk):
    from ..pagamentos_pdf import gerar_recibo_pagamento_pdf
    pagamento = get_object_or_404(Pagamento.objects.select_related('ordem', 'ordem__cliente'), pk=pk)
    if pagamento.status != 'PAGO':
        messages.error(request, 'O recibo só pode ser gerado para pagamentos com status Pago.')
        return redirect('ordem_detalhe', pk=pagamento.ordem.pk)
    pdf = gerar_recibo_pagamento_pdf(pagamento)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="recibo_pagamento_OS_{pagamento.ordem.numero}.pdf"'
    return response