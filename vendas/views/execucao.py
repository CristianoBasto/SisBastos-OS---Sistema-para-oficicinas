# vendas/views/execucao.py
# Ordens de serviço, produção, kanban, PDFs de orçamento e entrega

from ._base import *
from ._base import _decimal_post, _decimal_valor, _csv_response

# ─── Helpers internos ────────────────────────────────────────────────────────

def _salvar_itens_ordem(request, ordem):
    servicos_ids = request.POST.getlist('item_servico')
    descricoes = request.POST.getlist('item_descricao')
    quantidades = request.POST.getlist('item_quantidade')
    valores = request.POST.getlist('item_valor_unitario')
    ordem.itens_servico.all().delete()
    for index, servico_id in enumerate(servicos_ids):
        if not servico_id:
            continue
        quantidade = _decimal_valor(quantidades[index] if index < len(quantidades) else '1', '1')
        valor_unitario = _decimal_valor(valores[index] if index < len(valores) else '0', '0')
        servico = get_object_or_404(ServicoPeca, pk=servico_id)
        if valor_unitario <= 0:
            valor_unitario = servico.valor_base
        OrdemServicoItem.objects.create(
            ordem=ordem, servico=servico,
            descricao=descricoes[index] if index < len(descricoes) else '',
            quantidade=quantidade, valor_unitario=valor_unitario,
        )
    if not ordem.itens_servico.exists():
        OrdemServicoItem.objects.create(
            ordem=ordem, servico=ordem.servico, descricao=ordem.titulo,
            quantidade=Decimal('1'), valor_unitario=ordem.servico.valor_base,
        )
    materiais_ids = request.POST.getlist('item_material')
    materiais_descricoes = request.POST.getlist('item_material_descricao')
    materiais_quantidades = request.POST.getlist('item_material_quantidade')
    materiais_valores = request.POST.getlist('item_material_valor_unitario')
    ordem.itens_material.all().delete()
    for index, material_id in enumerate(materiais_ids):
        if not material_id:
            continue
        quantidade = _decimal_valor(materiais_quantidades[index] if index < len(materiais_quantidades) else '1', '1')
        valor_unitario = _decimal_valor(materiais_valores[index] if index < len(materiais_valores) else '0', '0')
        material = get_object_or_404(Material, pk=material_id)
        if valor_unitario <= 0:
            valor_unitario = material.valor_unitario
        OrdemServicoMaterial.objects.create(
            ordem=ordem, material=material,
            descricao=materiais_descricoes[index] if index < len(materiais_descricoes) else '',
            quantidade=quantidade, valor_unitario=valor_unitario,
        )
    ordem.save()


def _valor_servicos_post(request, servico_padrao):
    servicos_ids = request.POST.getlist('item_servico')
    quantidades = request.POST.getlist('item_quantidade')
    valores = request.POST.getlist('item_valor_unitario')
    total = Decimal('0.00')
    for index, servico_id in enumerate(servicos_ids):
        if not servico_id:
            continue
        servico = get_object_or_404(ServicoPeca, pk=servico_id)
        quantidade = _decimal_valor(quantidades[index] if index < len(quantidades) else '1', '1')
        valor_unitario = _decimal_valor(valores[index] if index < len(valores) else '0', '0')
        if valor_unitario <= 0:
            valor_unitario = servico.valor_base
        total += quantidade * valor_unitario
    return total if total > 0 else servico_padrao.valor_base


def _servico_padrao_post(request):
    servico_id = request.POST.get('servico')
    if not servico_id:
        servico_id = next((item for item in request.POST.getlist('item_servico') if item), None)
    return get_object_or_404(ServicoPeca, pk=servico_id)


def _valor_materiais_post(request):
    materiais_ids = request.POST.getlist('item_material')
    quantidades = request.POST.getlist('item_material_quantidade')
    valores = request.POST.getlist('item_material_valor_unitario')
    total = Decimal('0.00')
    for index, material_id in enumerate(materiais_ids):
        if not material_id:
            continue
        material = get_object_or_404(Material, pk=material_id)
        quantidade = _decimal_valor(quantidades[index] if index < len(quantidades) else '1', '1')
        valor_unitario = _decimal_valor(valores[index] if index < len(valores) else '0', '0')
        if valor_unitario <= 0:
            valor_unitario = material.valor_unitario
        total += quantidade * valor_unitario
    return total


def _materiais_post(request):
    materiais_ids = request.POST.getlist('item_material')
    descricoes = request.POST.getlist('item_material_descricao')
    quantidades = request.POST.getlist('item_material_quantidade')
    valores = request.POST.getlist('item_material_valor_unitario')
    itens = []
    for index, material_id in enumerate(materiais_ids):
        if not material_id:
            continue
        material = get_object_or_404(Material, pk=material_id)
        quantidade = _decimal_valor(quantidades[index] if index < len(quantidades) else '1', '1')
        valor_unitario = _decimal_valor(valores[index] if index < len(valores) else '0', '0')
        if valor_unitario <= 0:
            valor_unitario = material.valor_unitario
        itens.append({
            'material': material,
            'descricao': descricoes[index] if index < len(descricoes) else '',
            'quantidade': quantidade,
            'valor_unitario': valor_unitario,
        })
    return itens


def _estoque_insuficiente_materiais(itens):
    faltantes = []
    for item in itens:
        material = item['material']
        if item['quantidade'] > material.estoque_atual:
            faltantes.append(f'{material.nome}: solicitado {item["quantidade"]}, estoque {material.estoque_atual}')
    return faltantes


def _status_baixa_material(status):
    return status in ['PRODUCAO', 'FINALIZADO', 'ENTREGUE']


def _dividir_valor_parcelas(valor, parcelas):
    centavos = Decimal('0.01')
    valor_base = (valor / Decimal(parcelas)).quantize(centavos, rounding=ROUND_DOWN)
    valores = [valor_base for _ in range(parcelas)]
    diferenca = valor - sum(valores, Decimal('0.00'))
    if diferenca:
        valores[-1] += diferenca
    return valores


def _baixar_materiais_ordem(ordem, usuario=None):
    if ordem.materiais_baixados:
        return []
    faltantes = []
    with transaction.atomic():
        ordem_bloqueada = OrdemServico.objects.select_for_update().get(pk=ordem.pk)
        if ordem_bloqueada.materiais_baixados:
            return []
        itens = ordem_bloqueada.itens_material.select_related('material')
        for item in itens:
            material = Material.objects.select_for_update().get(pk=item.material_id)
            if item.quantidade > material.estoque_atual:
                faltantes.append(f'{material.nome}: solicitado {item.quantidade}, estoque {material.estoque_atual}')
        if faltantes:
            return faltantes
        for item in itens:
            material = Material.objects.select_for_update().get(pk=item.material_id)
            estoque_anterior = material.estoque_atual
            material.estoque_atual -= item.quantidade
            material.save(update_fields=['estoque_atual'])
            MovimentacaoMaterial.objects.create(
                material=material, ordem=ordem_bloqueada, tipo='BAIXA_OS',
                quantidade=item.quantidade, valor_unitario=item.valor_unitario,
                estoque_anterior=estoque_anterior, estoque_posterior=material.estoque_atual,
                observacao=f'Baixa automática da OS #{ordem_bloqueada.numero}',
                usuario=usuario,
            )
        ordem_bloqueada.materiais_baixados = True
        ordem_bloqueada.save(update_fields=['materiais_baixados'])
    ordem.refresh_from_db()
    return []


def _aplicar_fluxo_producao(ordem, status_anterior=None, usuario=None):
    atualizacoes = []
    agora = timezone.now()
    if ordem.status == 'PRODUCAO' and not ordem.producao_inicio:
        ordem.producao_inicio = agora
        ordem.checklist_servico_iniciado = True
        atualizacoes.extend(['producao_inicio', 'checklist_servico_iniciado'])
    if ordem.status in ['FINALIZADO', 'ENTREGUE']:
        if not ordem.producao_inicio:
            ordem.producao_inicio = agora
            atualizacoes.append('producao_inicio')
        if not ordem.producao_fim:
            ordem.producao_fim = agora
            atualizacoes.append('producao_fim')
        if not ordem.checklist_conferencia_final:
            ordem.checklist_conferencia_final = True
            atualizacoes.append('checklist_conferencia_final')
        if not ordem.checklist_pronto_entrega:
            ordem.checklist_pronto_entrega = True
            atualizacoes.append('checklist_pronto_entrega')
    if atualizacoes:
        ordem.save(update_fields=list(dict.fromkeys(atualizacoes)))
    if _status_baixa_material(ordem.status):
        return _baixar_materiais_ordem(ordem, usuario)
    return []


def _validar_desconto_ordem(request, servico_padrao):
    desconto = _decimal_post(request, 'desconto')
    forma_orcamento = request.POST.get('forma_pagamento_orcamento', 'A_VISTA')
    valor_servicos = _valor_servicos_post(request, servico_padrao)
    custo_material = _valor_materiais_post(request)
    custo_terceiros = _decimal_post(request, 'custo_terceiros')
    base = valor_servicos + custo_material + custo_terceiros
    if forma_orcamento == 'A_VISTA':
        limite = base * Decimal('0.05')
        if desconto > limite:
            return False, 'Para pagamento à vista, o desconto máximo permitido é de 5%.'
        return True, ''
    if usuario_tem_perfil(request.user, PERFIL_PRODUCAO) and not usuario_tem_perfil(request.user, PERFIL_GERENTE):
        limite = base * Decimal('0.03')
        if desconto > limite:
            return False, 'Usuário de execução pode conceder desconto máximo de 3% no orçamento.'
    return True, ''


def _gerar_orcamento_pdf_bytes(ordem):
    from ..orcamento_pdf import gerar_orcamento_pdf
    return gerar_orcamento_pdf(ordem)


def _salvar_orcamento_pdf(ordem):
    pdf = _gerar_orcamento_pdf_bytes(ordem)
    nome_arquivo = f'orcamento_OS_{ordem.numero}.pdf'
    if ordem.orcamento_pdf:
        ordem.orcamento_pdf.delete(save=False)
    ordem.orcamento_pdf.save(nome_arquivo, ContentFile(pdf), save=True)
    return pdf

def salvar_orcamento(request, pk=None):
    # ... sua lógica para carregar o objeto (obj) ...

    if request.method == 'POST':
            # Dentro da sua view, no bloco if request.method == 'POST':
        servicos_ids = request.POST.getlist('item_servico')
        descricoes = request.POST.getlist('item_descricao')
        quantidades = request.POST.getlist('item_quantidade')
        valores = request.POST.getlist('item_valor_unitario')

        for i in range(len(servicos_ids)):
            # Remove espaços em branco e verifica se o ID é nulo, vazio ou apenas texto vazio
            id_servico = servicos_ids[i].strip() if servicos_ids[i] else ""
            
            if not id_servico or id_servico == "":
                continue  # PULA A LINHA: Não deixa passar para o banco de dados

            # Só executa o create se passou pelo IF acima
            ItemServico.objects.create(
                ordem=ordem_gerada,
                servico_id=id_servico,
                descricao=descricoes[i],
                quantidade=quantidades[i] if quantidades[i] else 1,
                valor_unitario=valores[i] if valores[i] else 0
            )


        messages.success(request, "Orçamento salvo com sucesso!")
        return redirect('sua_url_de_sucesso')

    # ... restante da sua view para renderizar o GET ...



def _telefone_whatsapp(telefone):
    digitos = re.sub(r'\D', '', telefone or '')
    if len(digitos) in [10, 11]:
        return f'55{digitos}'
    return digitos


# ─── Ordens de Serviço ───────────────────────────────────────────────────────

STATUS_OS_ENCERRADA = ['FINALIZADO', 'ENTREGUE', 'CANCELADO']


def _usuario_pode_mudar_status_ordem(user, ordem):
    if ordem.status == 'ORCAMENTO':
        return usuario_tem_perfil(user, PERFIL_GERENTE, PERFIL_FINANCEIRO)
    return usuario_tem_perfil(user, PERFIL_GERENTE) or ordem.usuario_id == user.id


def _os_aberta_para_veiculo(veiculo_id, ordem_id=None):
    if not veiculo_id:
        return None

    ordens = OrdemServico.objects.filter(veiculo_id=veiculo_id).exclude(status__in=STATUS_OS_ENCERRADA)
    if ordem_id:
        ordens = ordens.exclude(pk=ordem_id)
    return ordens.order_by('-data_abertura').first()


@login_required
def ordem_lista(request):
    q = request.GET.get('q', '')
    status = request.GET.get('status', '')
    prioridade = request.GET.get('prioridade', '')
    ordens = OrdemServico.objects.select_related('cliente', 'servico')
    if q:
        ordens = ordens.filter(Q(numero__icontains=q) | Q(cliente__nome__icontains=q) | Q(titulo__icontains=q))
    if status:
        ordens = ordens.filter(status=status)
    if prioridade:
        ordens = ordens.filter(prioridade=prioridade)
    page = Paginator(ordens, 20).get_page(request.GET.get('page'))
    return render(request, 'vendas/ordem_lista.html', {
        'page': page, 'q': q, 'status_sel': status, 'prioridade_sel': prioridade,
        'status_choices': OrdemServico.STATUS_CHOICES,
        'prioridade_choices': OrdemServico.PRIORIDADE_CHOICES,
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_nova(request):
    clientes = Cliente.objects.filter(ativo=True).order_by('nome')
    veiculos = Veiculo.objects.filter(ativo=True).select_related('cliente').order_by('placa')
    servicos = ServicoPeca.objects.filter(ativo=True).order_by('nome')
    materiais = Material.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        cliente_id = request.POST.get('cliente')
        if not cliente_id:
            messages.error(request, 'Selecione um cliente válido para a ordem de serviço.')
            return redirect('ordem_nova')
        titulo_ordem = request.POST.get('titulo', '').strip().upper()
        if not titulo_ordem:
            messages.error(request, 'Informe a descrição do serviço principal.')
            return redirect('ordem_nova')
        veiculo_id = request.POST.get('veiculo') or None
        if veiculo_id and not Veiculo.objects.filter(pk=veiculo_id, cliente_id=cliente_id, ativo=True).exists():
            messages.error(request, 'Selecione um veículo válido para o cliente informado.')
            return redirect('ordem_nova')
        os_aberta = _os_aberta_para_veiculo(veiculo_id)
        if os_aberta:
            messages.error(request, f'O veículo já possui a OS #{os_aberta.numero} em aberto. Finalize essa OS antes de criar outra.')
            return redirect('ordem_nova')
        servico_padrao = _servico_padrao_post(request)
        desconto_ok, mensagem_desconto = _validar_desconto_ordem(request, servico_padrao)
        if not desconto_ok:
            messages.error(request, mensagem_desconto)
            return redirect('ordem_nova')
        forma_orcamento = request.POST.get('forma_pagamento_orcamento', 'A_VISTA')
        parcelas_orcamento = int(request.POST.get('parcelas_orcamento') or 1)
        if forma_orcamento not in ['CARTAO', 'BOLETO']:
            parcelas_orcamento = 1
        parcelas_orcamento = max(1, min(parcelas_orcamento, 3))
        status_ordem = 'ORCAMENTO'
        materiais_post = _materiais_post(request)
        if _status_baixa_material(status_ordem):
            faltantes = _estoque_insuficiente_materiais(materiais_post)
            if faltantes:
                messages.error(request, 'Estoque insuficiente para iniciar/finalizar a OS: ' + '; '.join(faltantes))
                return redirect('ordem_nova')
        ordem = OrdemServico(
            numero=OrdemServico.gerar_numero(),
            cliente_id=cliente_id, veiculo_id=veiculo_id, servico=servico_padrao,
            titulo=titulo_ordem, status=status_ordem,
            prioridade=request.POST.get('prioridade', 'NORMAL'),
            prazo_entrega=request.POST.get('prazo_entrega') or None,
            medidas='', observacoes_tecnicas='',
            diagnostico=request.POST.get('diagnostico', ''),
            km_entrada=request.POST.get('km_entrada') or None,
            checklist_oleo=request.POST.get('checklist_oleo') == 'on',
            checklist_pneus=request.POST.get('checklist_pneus') == 'on',
            checklist_freios=request.POST.get('checklist_freios') == 'on',
            checklist_suspensao=request.POST.get('checklist_suspensao') == 'on',
            checklist_bateria=request.POST.get('checklist_bateria') == 'on',
            checklist_luzes=request.POST.get('checklist_luzes') == 'on',
            checklist_arrefecimento=request.POST.get('checklist_arrefecimento') == 'on',
            checklist_entrada_saida=request.POST.get('checklist_entrada_saida') == 'on',
            custo_material=_valor_materiais_post(request),
            custo_mao_obra=Decimal('0.00'),
            custo_terceiros=_decimal_post(request, 'custo_terceiros'),
            margem_percentual=Decimal('0.00'),
            desconto=_decimal_post(request, 'desconto'),
            forma_pagamento_orcamento=forma_orcamento,
            parcelas_orcamento=parcelas_orcamento,
            usuario=request.user,
        )
        ordem.save()
        _salvar_itens_ordem(request, ordem)
        faltantes = _aplicar_fluxo_producao(ordem, usuario=request.user)
        if faltantes:
            messages.error(request, 'Estoque insuficiente para baixar materiais: ' + '; '.join(faltantes))
            return redirect('ordem_editar', pk=ordem.pk)
        registrar_atividade(ordem, request.user, 'OS_CRIADA', f'OS #{ordem.numero} criada.')
        messages.success(request, f'Ordem de serviço #{ordem.numero} criada com sucesso!')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/ordem_form.html', {
        'titulo': 'Nova Ordem de Serviço', 'clientes': clientes, 'veiculos': veiculos,
        'servicos': servicos, 'materiais': materiais,
        'status_choices': OrdemServico.STATUS_CHOICES,
        'pode_alterar_status': False,
        'prioridade_choices': OrdemServico.PRIORIDADE_CHOICES,
        'forma_orcamento_choices': OrdemServico.FORMA_ORCAMENTO_CHOICES,
        'parcelas_opcoes': range(1, 4),
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO)
def ordem_editar(request, pk):
    ordem = get_object_or_404(OrdemServico, pk=pk)
    if ordem.pagamento_registrado:
        messages.warning(request, f'A OS #{ordem.numero} possui pagamento registrado. Exclua o pagamento antes de modificar a ordem.')
        return redirect('ordem_detalhe', pk=ordem.pk)
    clientes = Cliente.objects.filter(ativo=True).order_by('nome')
    veiculos = Veiculo.objects.filter(ativo=True).select_related('cliente').order_by('placa')
    servicos = ServicoPeca.objects.filter(ativo=True).order_by('nome')
    materiais = Material.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        status_anterior = ordem.status
        valor_total_anterior = ordem.valor_total
        cliente_id = ordem.cliente_id
        if not cliente_id:
            messages.error(request, 'Selecione um cliente válido para a ordem de serviço.')
            return redirect('ordem_editar', pk=ordem.pk)
        titulo_ordem = request.POST.get('titulo', '').strip().upper()
        if not titulo_ordem:
            messages.error(request, 'Informe a descrição do serviço principal.')
            return redirect('ordem_editar', pk=ordem.pk)
        veiculo_id = ordem.veiculo_id
        if veiculo_id and not Veiculo.objects.filter(pk=veiculo_id, cliente_id=cliente_id, ativo=True).exists():
            messages.error(request, 'Selecione um veículo válido para o cliente informado.')
            return redirect('ordem_editar', pk=ordem.pk)
        os_aberta = _os_aberta_para_veiculo(veiculo_id, ordem.pk)
        if os_aberta:
            messages.error(request, f'O veículo já possui a OS #{os_aberta.numero} em aberto. Finalize essa OS antes de vincular outra.')
            return redirect('ordem_editar', pk=ordem.pk)
        servico_padrao = _servico_padrao_post(request)
        desconto_ok, mensagem_desconto = _validar_desconto_ordem(request, servico_padrao)
        if not desconto_ok:
            messages.error(request, mensagem_desconto)
            return redirect('ordem_editar', pk=ordem.pk)
        forma_orcamento = request.POST.get('forma_pagamento_orcamento', 'A_VISTA')
        parcelas_orcamento = int(request.POST.get('parcelas_orcamento') or 1)
        if forma_orcamento not in ['CARTAO', 'BOLETO']:
            parcelas_orcamento = 1
        parcelas_orcamento = max(1, min(parcelas_orcamento, 3))
        status_ordem = request.POST.get('status', 'ORCAMENTO')
        if status_ordem != ordem.status and not _usuario_pode_mudar_status_ordem(request.user, ordem):
            messages.error(request, 'Somente o gerente ou o usuário que criou a OS pode alterar o status.')
            return redirect('ordem_editar', pk=ordem.pk)
        materiais_post = _materiais_post(request)
        if not ordem.materiais_baixados and _status_baixa_material(status_ordem):
            faltantes = _estoque_insuficiente_materiais(materiais_post)
            if faltantes:
                messages.error(request, 'Estoque insuficiente para iniciar/finalizar a OS: ' + '; '.join(faltantes))
                return redirect('ordem_editar', pk=ordem.pk)
        ordem.cliente_id = cliente_id
        ordem.veiculo_id = veiculo_id
        ordem.servico = servico_padrao
        ordem.titulo = titulo_ordem
        ordem.status = status_ordem
        ordem.prioridade = request.POST.get('prioridade', 'NORMAL')
        ordem.prazo_entrega = request.POST.get('prazo_entrega') or None
        ordem.medidas = ''
        ordem.observacoes_tecnicas = ''
        ordem.diagnostico = request.POST.get('diagnostico', '')
        ordem.km_entrada = request.POST.get('km_entrada') or None
        ordem.checklist_oleo = request.POST.get('checklist_oleo') == 'on'
        ordem.checklist_pneus = request.POST.get('checklist_pneus') == 'on'
        ordem.checklist_freios = request.POST.get('checklist_freios') == 'on'
        ordem.checklist_suspensao = request.POST.get('checklist_suspensao') == 'on'
        ordem.checklist_bateria = request.POST.get('checklist_bateria') == 'on'
        ordem.checklist_luzes = request.POST.get('checklist_luzes') == 'on'
        ordem.checklist_arrefecimento = request.POST.get('checklist_arrefecimento') == 'on'
        ordem.checklist_entrada_saida = request.POST.get('checklist_entrada_saida') == 'on'
        ordem.custo_material = _valor_materiais_post(request)
        ordem.custo_mao_obra = Decimal('0.00')
        ordem.custo_terceiros = _decimal_post(request, 'custo_terceiros')
        ordem.margem_percentual = Decimal('0.00')
        ordem.desconto = _decimal_post(request, 'desconto')
        ordem.forma_pagamento_orcamento = forma_orcamento
        ordem.parcelas_orcamento = parcelas_orcamento
        ordem.save()
        _salvar_itens_ordem(request, ordem)
        ordem.refresh_from_db(fields=['valor_total'])
        if ordem.valor_total > valor_total_anterior and ordem.status != 'ORCAMENTO':
            status_ordem = 'ORCAMENTO'
            ordem.status = status_ordem
            ordem.save(update_fields=['status', 'valor_total', 'parcelas_orcamento', 'custo_mao_obra', 'margem_percentual', 'custo_material'])
            registrar_atividade(
                ordem, request.user, 'STATUS_ALTERADO',
                'Status retornou para Aguardando Aprovação porque o valor da OS aumentou.',
            )
        faltantes = _aplicar_fluxo_producao(ordem, status_anterior, request.user)
        if faltantes:
            messages.error(request, 'Estoque insuficiente para baixar materiais: ' + '; '.join(faltantes))
            return redirect('ordem_editar', pk=ordem.pk)
        messages.success(request, 'Ordem de serviço atualizada com sucesso!')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/ordem_form.html', {
        'titulo': 'Editar Ordem de Serviço', 'obj': ordem,
        'clientes': clientes, 'veiculos': veiculos, 'servicos': servicos, 'materiais': materiais,
        'status_choices': OrdemServico.STATUS_CHOICES,
        'pode_alterar_status': _usuario_pode_mudar_status_ordem(request.user, ordem),
        'prioridade_choices': OrdemServico.PRIORIDADE_CHOICES,
        'forma_orcamento_choices': OrdemServico.FORMA_ORCAMENTO_CHOICES,
        'parcelas_opcoes': range(1, 4),
    })


@login_required
def ordem_detalhe(request, pk):
    ordem = get_object_or_404(OrdemServico.objects.select_related('cliente', 'veiculo', 'servico', 'usuario'), pk=pk)
    pagamentos = ordem.pagamentos.all().order_by('data_vencimento', 'data_pagamento', 'id')
    faturamentos = ordem.faturamentos.select_related('usuario_gerou', 'usuario_emitou_nf').order_by('-data_geracao')
    faturamento_ativo = faturamentos.exclude(status='CANCELADA').first()
    total_faturado = sum((fat.valor for fat in faturamentos.exclude(status='CANCELADA')), Decimal('0.00'))
    total_recebido = ordem.saldo_pago
    saldo_receber = max(total_faturado - total_recebido, Decimal('0.00'))
    nf_emitidas = [fat.numero_nota_fiscal for fat in faturamentos if fat.status == 'NF_EMITIDA' and fat.numero_nota_fiscal]
    qtd_recebimentos = pagamentos.count()
    qtd_pendentes = pagamentos.filter(status='PENDENTE').count()
    if qtd_recebimentos:
        status_recebimento = f'pendente em {qtd_pendentes} parcela(s)' if qtd_pendentes else 'quitado'
    else:
        status_recebimento = 'sem recebimento gerado'
    atividades = ordem.atividades.select_related('usuario', 'pagamento')[:20]
    return render(request, 'vendas/ordem_detalhe.html', {
        'ordem': ordem, 'pagamentos': pagamentos, 'faturamentos': faturamentos,
        'faturamento_ativo': faturamento_ativo, 'total_faturado': total_faturado,
        'total_recebido': total_recebido, 'saldo_receber': saldo_receber,
        'nf_emitidas': nf_emitidas, 'status_recebimento': status_recebimento,
        'atividades': atividades,
    })


# ─── Produção / Kanban ───────────────────────────────────────────────────────

@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def producao_kanban(request):
    hoje = timezone.localdate()
    colunas = [
        ('APROVADO', 'Aprovado'),
        ('AGUARDANDO_MATERIAL', 'Aguardando peça'),
        ('PRODUCAO', 'Em execução'),
        ('FINALIZADO', 'Finalizado'),
    ]
    fluxo_status = [status for status, _label in colunas]
    status_labels = dict(colunas)

    colunas_data = []
    for status, label in colunas:
        ordens = list(
            OrdemServico.objects.filter(status=status)
            .select_related('cliente', 'veiculo', 'servico', 'usuario')
            .prefetch_related('usuario__groups')
            .order_by('prazo_entrega', '-data_abertura')
        )
        status_atual_indice = fluxo_status.index(status)
        status_vizinhos = [(status, label)]
        if status_atual_indice > 0:
            status_anterior = fluxo_status[status_atual_indice - 1]
            status_vizinhos.append((status_anterior, status_labels[status_anterior]))
        if status_atual_indice < len(fluxo_status) - 1:
            status_seguinte = fluxo_status[status_atual_indice + 1]
            status_vizinhos.append((status_seguinte, status_labels[status_seguinte]))
        if status == 'FINALIZADO':
            status_vizinhos = []
        for ordem in ordens:
            ordem.kanban_status_choices = status_vizinhos

        colunas_data.append({
            'status': status, 'label': label,
            'ordens': ordens,
        })
    return render(request, 'vendas/producao_kanban.html', {
        'colunas': colunas_data,
        'prioridades_dia': OrdemServico.objects.filter(
            Q(prioridade__in=['URGENTE', 'ALTA']) | Q(prazo_entrega__lte=hoje)
        ).exclude(status__in=['FINALIZADO', 'ENTREGUE', 'CANCELADO']).select_related('cliente', 'veiculo', 'servico').order_by('prazo_entrega', 'prioridade')[:8],
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def producao_relatorio(request):
    hoje = timezone.localdate()
    data_inicio = request.GET.get('inicio') or hoje.replace(day=1).isoformat()
    data_fim = request.GET.get('fim') or hoje.isoformat()
    ordens = OrdemServico.objects.filter(data_abertura__date__gte=data_inicio, data_abertura__date__lte=data_fim)
    finalizadas = ordens.filter(status__in=['FINALIZADO', 'ENTREGUE'])
    em_producao = OrdemServico.objects.filter(status='PRODUCAO')
    aguardando_material = OrdemServico.objects.filter(status='AGUARDANDO_MATERIAL')
    atrasadas = OrdemServico.objects.exclude(status__in=['FINALIZADO', 'ENTREGUE', 'CANCELADO']).filter(prazo_entrega__lt=hoje)
    tempos = [
        ordem.producao_fim - ordem.producao_inicio
        for ordem in finalizadas
        if ordem.producao_inicio and ordem.producao_fim
    ]
    tempo_medio_horas = None
    if tempos:
        segundos = sum((t.total_seconds() for t in tempos), 0) / len(tempos)
        tempo_medio_horas = segundos / 3600
    ranking_servicos = finalizadas.values('servico__nome').annotate(
        qtd=Count('id'), total=Sum('valor_total'),
    ).order_by('-qtd')[:10]
    return render(request, 'vendas/producao_relatorio.html', {
        'inicio': data_inicio, 'fim': data_fim, 'finalizadas': finalizadas,
        'em_producao': em_producao, 'aguardando_material': aguardando_material,
        'atrasadas': atrasadas, 'tempo_medio_horas': tempo_medio_horas,
        'ranking_servicos': ranking_servicos,
    })


@require_POST
@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_alterar_status(request, pk):
    ordem = get_object_or_404(OrdemServico.objects.select_related('usuario'), pk=pk)
    novo_status = request.POST.get('status')
    status_validos = dict(OrdemServico.STATUS_CHOICES)
    if novo_status not in status_validos:
        messages.error(request, 'Status inválido.')
        return redirect(request.POST.get('next') or 'producao_kanban')
    if not _usuario_pode_mudar_status_ordem(request.user, ordem):
        messages.error(request, 'Somente o gerente ou o usuário que criou a OS pode alterar o status.')
        return redirect(request.POST.get('next') or 'producao_kanban')
    if ordem.status == 'FINALIZADO':
        messages.warning(request, f'A OS #{ordem.numero} já está finalizada e aguardando retirada.')
        return redirect(request.POST.get('next') or 'producao_kanban')
    fluxo_status = ['APROVADO', 'AGUARDANDO_MATERIAL', 'PRODUCAO', 'FINALIZADO']
    if ordem.status in fluxo_status:
        indice_atual = fluxo_status.index(ordem.status)
        status_permitidos = {ordem.status}
        if indice_atual > 0:
            status_permitidos.add(fluxo_status[indice_atual - 1])
        if indice_atual < len(fluxo_status) - 1:
            status_permitidos.add(fluxo_status[indice_atual + 1])
        if novo_status not in status_permitidos:
            messages.error(request, 'Só é permitido mover a OS para o status anterior ou seguinte.')
            return redirect(request.POST.get('next') or 'producao_kanban')
    if novo_status == ordem.status:
        messages.info(request, f'A OS #{ordem.numero} já está em {status_validos[novo_status]}.')
        return redirect(request.POST.get('next') or 'producao_kanban')
    if ordem.pagamento_registrado and novo_status not in [ordem.status, 'ENTREGUE']:
        messages.warning(request, f'A OS #{ordem.numero} possui pagamento registrado. Exclua o pagamento antes de modificar a ordem.')
        return redirect(request.POST.get('next') or 'producao_kanban')
    if not ordem.materiais_baixados and _status_baixa_material(novo_status):
        faltantes = _estoque_insuficiente_materiais([
            {'material': item.material, 'quantidade': item.quantidade}
            for item in ordem.itens_material.select_related('material')
        ])
        if faltantes:
            messages.error(request, 'Estoque insuficiente para mover a OS: ' + '; '.join(faltantes))
            return redirect(request.POST.get('next') or 'producao_kanban')
    status_anterior = ordem.status
    ordem.status = novo_status
    ordem.save(update_fields=['status', 'valor_total', 'parcelas_orcamento', 'custo_mao_obra', 'margem_percentual', 'custo_material'])
    faltantes = _aplicar_fluxo_producao(ordem, status_anterior, request.user)
    if faltantes:
        messages.error(request, 'Estoque insuficiente para baixar materiais: ' + '; '.join(faltantes))
    else:
        registrar_atividade(
            ordem, request.user, 'STATUS_ALTERADO',
            f'Status alterado de {status_validos.get(status_anterior, status_anterior)} para {status_validos[novo_status]}.',
        )
        messages.success(request, f'OS #{ordem.numero} movida para {status_validos[novo_status]}.')
    return redirect(request.POST.get('next') or 'producao_kanban')


# ─── PDFs de Orçamento e Entrega ─────────────────────────────────────────────

@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO)
def ordem_orcamento_pdf(request, pk):
    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'veiculo', 'servico', 'usuario'), pk=pk,
    )
    pdf = _gerar_orcamento_pdf_bytes(ordem)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="orcamento_OS_{ordem.numero}.pdf"'
    return response


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO)
def ordem_orcamento_whatsapp(request, pk):
    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'veiculo', 'servico', 'usuario'), pk=pk,
    )
    _salvar_orcamento_pdf(ordem)
    link_pdf = request.build_absolute_uri(ordem.orcamento_pdf.url)
    valor = f'{ordem.valor_total:.2f}'.replace('.', ',')
    mensagem = (
        f'Olá, {ordem.cliente.nome}. Segue o orçamento da OS #{ordem.numero} '
        f'no valor de R$ {valor}. Link do orçamento: {link_pdf}'
    )
    telefone = _telefone_whatsapp(ordem.cliente.telefone)
    if telefone:
        url = f'https://web.whatsapp.com/send?phone={telefone}&text={quote(mensagem)}'
    else:
        url = f'https://web.whatsapp.com/send?text={quote(mensagem)}'
    return redirect(url)


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_ficha_producao_pdf(request, pk):
    from ..producao_pdf import gerar_ficha_producao_pdf
    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'servico', 'usuario'), pk=pk,
    )
    pdf = gerar_ficha_producao_pdf(ordem)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="ficha_producao_OS_{ordem.numero}.pdf"'
    return response


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_entregar(request, pk):
    ordem = get_object_or_404(OrdemServico.objects.select_related('cliente', 'servico'), pk=pk)
    if ordem.status not in ['FINALIZADO', 'ENTREGUE']:
        messages.warning(request, f'A OS #{ordem.numero} precisa estar finalizada para registrar entrega.')
        return redirect('ordem_detalhe', pk=ordem.pk)
    if request.method == 'POST':
        ordem.recebido_por = request.POST.get('recebido_por', '').strip()
        ordem.documento_recebedor = request.POST.get('documento_recebedor', '').strip()
        ordem.data_entrega = timezone.now()
        ordem.status = 'ENTREGUE'
        ordem.checklist_pronto_entrega = True
        if not ordem.producao_inicio:
            ordem.producao_inicio = timezone.now()
        if not ordem.producao_fim:
            ordem.producao_fim = timezone.now()
        ordem.save(update_fields=[
            'recebido_por', 'documento_recebedor', 'data_entrega', 'status',
            'checklist_pronto_entrega', 'producao_inicio', 'producao_fim',
            'valor_total', 'parcelas_orcamento', 'custo_mao_obra', 'margem_percentual', 'custo_material',
        ])
        registrar_atividade(
            ordem, request.user, 'ENTREGA_REGISTRADA',
            f'Entrega registrada para {ordem.recebido_por or "recebedor não informado"}.',
        )
        messages.success(request, f'Entrega da OS #{ordem.numero} registrada com sucesso.')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/ordem_entrega_form.html', {'ordem': ordem})


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_entrega_pdf(request, pk):
    from ..entrega_pdf import gerar_comprovante_entrega_pdf
    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'servico', 'usuario'), pk=pk,
    )
    pdf = gerar_comprovante_entrega_pdf(ordem)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="comprovante_entrega_OS_{ordem.numero}.pdf"'
    return response
