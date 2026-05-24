# vendas/views/cadastro.py
# Clientes, veículos, serviços, materiais, usuários, backup e exportações CSV

from ._base import *
from ._base import _decimal_post, _decimal_valor, _csv_response

# ─── Clientes ────────────────────────────────────────────────────────────────

def _limpar_documento_cliente(documento):
    return Cliente.limpar_documento(documento)


def _cliente_documento_duplicado(documento, cliente_id=None):
    documento_limpo = _limpar_documento_cliente(documento)
    if not documento_limpo:
        return None
    clientes = Cliente.objects.exclude(documento='').only('id', 'codigo', 'nome', 'documento')
    if cliente_id:
        clientes = clientes.exclude(pk=cliente_id)
    for cliente in clientes:
        if _limpar_documento_cliente(cliente.documento) == documento_limpo:
            return cliente
    return None


def _erro_documento_cliente(documento):
    return Cliente.validar_documento(documento)


def _identificacao_cliente_alterada(cliente, nome, documento):
    nome_alterado = (cliente.nome or '').strip() != (nome or '').strip()
    documento_alterado = Cliente.limpar_documento(cliente.documento) != Cliente.limpar_documento(documento)
    return nome_alterado or documento_alterado


@login_required
def cliente_lista(request):
    q = request.GET.get('q', '')
    clientes = Cliente.objects.all()
    if q:
        clientes = clientes.filter(Q(nome__icontains=q) | Q(documento__icontains=q) | Q(telefone__icontains=q))
        if q.isdigit():
            clientes = clientes | Cliente.objects.filter(codigo=int(q))
    page = Paginator(clientes, 20).get_page(request.GET.get('page'))
    return render(request, 'vendas/cliente_lista.html', {'page': page, 'q': q})


@login_required
def cliente_novo(request):
    if request.method == 'POST':
        documento = _limpar_documento_cliente(request.POST.get('documento', ''))
        erro_documento = _erro_documento_cliente(documento)
        if erro_documento:
            messages.error(request, erro_documento)
            return render(request, 'vendas/cliente_form.html', {'titulo': 'Novo Cliente', 'obj': request.POST})
        cliente_existente = _cliente_documento_duplicado(documento)
        if cliente_existente:
            messages.error(
                request,
                f'Este CPF/CNPJ já está cadastrado para o cliente #{cliente_existente.codigo} - {cliente_existente.nome}.'
            )
            return render(request, 'vendas/cliente_form.html', {'titulo': 'Novo Cliente', 'obj': request.POST})
        cliente = Cliente.objects.create(
            nome=request.POST['nome'],
            documento=documento,
            responsavel=request.POST.get('responsavel', ''),
            telefone=request.POST.get('telefone', ''),
            email=request.POST.get('email', ''),
            endereco=request.POST.get('endereco', ''),
            cidade=request.POST.get('cidade', ''),
            observacoes=request.POST.get('observacoes', ''),
        )
        messages.success(request, f'Cliente {cliente.nome} cadastrado com sucesso!')
        return redirect('cliente_detalhe', pk=cliente.pk)
    return render(request, 'vendas/cliente_form.html', {'titulo': 'Novo Cliente'})


@login_required
def cliente_editar(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    bloquear_identificacao = cliente.tem_vinculo_operacional()
    if request.method == 'POST':
        documento = _limpar_documento_cliente(request.POST.get('documento', ''))
        if bloquear_identificacao and _identificacao_cliente_alterada(cliente, request.POST.get('nome', ''), documento):
            messages.error(
                request,
                'Este cliente possui ordem de serviço ou pagamento vinculado. Nome e CPF/CNPJ não podem ser alterados.'
            )
            return render(request, 'vendas/cliente_form.html', {
                'titulo': 'Editar Cliente', 'obj': cliente, 'bloquear_identificacao': bloquear_identificacao,
            })
        erro_documento = _erro_documento_cliente(documento)
        if erro_documento:
            messages.error(request, erro_documento)
            cliente.nome = request.POST.get('nome', cliente.nome)
            cliente.documento = documento
            cliente.responsavel = request.POST.get('responsavel', cliente.responsavel)
            cliente.telefone = request.POST.get('telefone', cliente.telefone)
            cliente.email = request.POST.get('email', cliente.email)
            cliente.endereco = request.POST.get('endereco', cliente.endereco)
            cliente.cidade = request.POST.get('cidade', cliente.cidade)
            cliente.observacoes = request.POST.get('observacoes', cliente.observacoes)
            cliente.ativo = request.POST.get('ativo') == 'on'
            return render(request, 'vendas/cliente_form.html', {
                'titulo': 'Editar Cliente', 'obj': cliente, 'bloquear_identificacao': bloquear_identificacao,
            })
        cliente_existente = _cliente_documento_duplicado(documento, cliente_id=cliente.pk)
        if cliente_existente:
            messages.error(
                request,
                f'Este CPF/CNPJ já está cadastrado para o cliente #{cliente_existente.codigo} - {cliente_existente.nome}.'
            )
            cliente.nome = request.POST.get('nome', cliente.nome)
            cliente.documento = documento
            cliente.responsavel = request.POST.get('responsavel', cliente.responsavel)
            cliente.telefone = request.POST.get('telefone', cliente.telefone)
            cliente.email = request.POST.get('email', cliente.email)
            cliente.endereco = request.POST.get('endereco', cliente.endereco)
            cliente.cidade = request.POST.get('cidade', cliente.cidade)
            cliente.observacoes = request.POST.get('observacoes', cliente.observacoes)
            cliente.ativo = request.POST.get('ativo') == 'on'
            return render(request, 'vendas/cliente_form.html', {
                'titulo': 'Editar Cliente', 'obj': cliente, 'bloquear_identificacao': bloquear_identificacao,
            })
        cliente.nome = request.POST['nome']
        cliente.documento = documento
        cliente.responsavel = request.POST.get('responsavel', '')
        cliente.telefone = request.POST.get('telefone', '')
        cliente.email = request.POST.get('email', '')
        cliente.endereco = request.POST.get('endereco', '')
        cliente.cidade = request.POST.get('cidade', '')
        cliente.observacoes = request.POST.get('observacoes', '')
        cliente.ativo = request.POST.get('ativo') == 'on'
        cliente.save()
        messages.success(request, 'Cliente atualizado com sucesso!')
        return redirect('cliente_detalhe', pk=cliente.pk)
    return render(request, 'vendas/cliente_form.html', {
        'titulo': 'Editar Cliente', 'obj': cliente, 'bloquear_identificacao': bloquear_identificacao,
    })


@login_required
@require_GET
def api_cnpj(request, cnpj):
    cnpj_limpo = re.sub(r'\D', '', cnpj or '')
    if len(cnpj_limpo) != 14:
        return JsonResponse({'erro': 'CNPJ inválido.'}, status=400)
    url = f'https://brasilapi.com.br/api/cnpj/v1/{cnpj_limpo}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'sisbastos-os'})
        with urllib.request.urlopen(req, timeout=8) as response:
            data = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        status = 404 if exc.code == 404 else 502
        return JsonResponse({'erro': 'CNPJ não encontrado.'}, status=status)
    except Exception:
        return JsonResponse({'erro': 'Não foi possível consultar o CNPJ agora.'}, status=502)
    endereco_partes = [
        data.get('descricao_tipo_de_logradouro'), data.get('logradouro'),
        data.get('numero'), data.get('complemento'),
        data.get('bairro'), data.get('cep'),
    ]
    endereco = ', '.join(str(parte).strip() for parte in endereco_partes if parte)
    return JsonResponse({
        'cnpj': data.get('cnpj', cnpj_limpo),
        'nome': data.get('razao_social') or data.get('nome_fantasia') or '',
        'nome_fantasia': data.get('nome_fantasia') or '',
        'endereco': endereco,
        'cidade': data.get('municipio') or '',
        'estado': data.get('uf') or '',
        'email': data.get('email') or '',
    })


@login_required
def cliente_detalhe(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    ordens = cliente.ordens.select_related('veiculo', 'servico').order_by('-data_abertura')
    pagamentos = Pagamento.objects.filter(ordem__cliente=cliente).select_related('ordem')[:20]
    veiculos = cliente.veiculos.order_by('-ativo', 'placa')
    return render(request, 'vendas/cliente_detalhe.html', {
        'cliente': cliente, 'ordens': ordens, 'pagamentos': pagamentos, 'veiculos': veiculos,
    })


# ─── Veículos ────────────────────────────────────────────────────────────────

@login_required
def veiculo_lista(request):
    q = request.GET.get('q', '')
    veiculos = Veiculo.objects.select_related('cliente')
    if q:
        veiculos = veiculos.filter(
            Q(placa__icontains=q) | Q(modelo__icontains=q)
            | Q(marca__icontains=q) | Q(cliente__nome__icontains=q)
        )
    page = Paginator(veiculos, 20).get_page(request.GET.get('page'))
    return render(request, 'vendas/veiculo_lista.html', {'page': page, 'q': q})


@login_required
def veiculo_detalhe(request, pk):
    veiculo = get_object_or_404(Veiculo.objects.select_related('cliente'), pk=pk)
    ordens = veiculo.ordens.select_related('cliente', 'servico').order_by('-data_abertura')
    servicos = OrdemServicoItem.objects.filter(ordem__veiculo=veiculo).values(
    'servico__nome'
).annotate(qtd=Count('id'), total=Sum('quantidade')).order_by('-qtd')[:10]
    return render(request, 'vendas/veiculo_detalhe.html', {
        'veiculo': veiculo, 'ordens': ordens, 'servicos': servicos,
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def veiculo_novo(request):
    clientes = Cliente.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        veiculo = Veiculo.objects.create(
            cliente_id=request.POST.get('cliente'),
            placa=request.POST.get('placa', ''),
            marca=request.POST.get('marca', ''),
            modelo=request.POST.get('modelo', ''),
            ano=request.POST.get('ano') or None,
            cor=request.POST.get('cor', ''),
            chassi=request.POST.get('chassi', ''),
            quilometragem=request.POST.get('quilometragem') or None,
            observacoes=request.POST.get('observacoes', ''),
        )
        messages.success(request, f'Veículo {veiculo.placa} cadastrado com sucesso!')
        return redirect('veiculo_lista')
    return render(request, 'vendas/veiculo_form.html', {'titulo': 'Novo Veículo', 'clientes': clientes})


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def veiculo_editar(request, pk):
    veiculo = get_object_or_404(Veiculo, pk=pk)
    clientes = Cliente.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        veiculo.cliente_id = request.POST.get('cliente')
        veiculo.placa = request.POST.get('placa', '')
        veiculo.marca = request.POST.get('marca', '')
        veiculo.modelo = request.POST.get('modelo', '')
        veiculo.ano = request.POST.get('ano') or None
        veiculo.cor = request.POST.get('cor', '')
        veiculo.chassi = request.POST.get('chassi', '')
        veiculo.quilometragem = request.POST.get('quilometragem') or None
        veiculo.observacoes = request.POST.get('observacoes', '')
        veiculo.ativo = request.POST.get('ativo') == 'on'
        veiculo.save()
        messages.success(request, f'Veículo {veiculo.placa} atualizado com sucesso!')
        return redirect('veiculo_lista')
    return render(request, 'vendas/veiculo_form.html', {
        'titulo': 'Editar Veículo', 'obj': veiculo, 'clientes': clientes,
    })


# ─── Serviços ────────────────────────────────────────────────────────────────

@login_required
def servico_lista(request):
    q = request.GET.get('q', '')
    servicos = ServicoPeca.objects.filter(ativo=True)
    if q:
        servicos = servicos.filter(Q(nome__icontains=q) | Q(codigo__icontains=q) | Q(descricao__icontains=q))
    page = Paginator(servicos, 20).get_page(request.GET.get('page'))
    return render(request, 'vendas/servico_lista.html', {'page': page, 'q': q})


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def servico_novo(request):
    if request.method == 'POST':
        servico = ServicoPeca.objects.create(
            nome=request.POST['nome'],
            categoria=request.POST.get('categoria', 'OUTROS'),
            descricao=request.POST.get('descricao', ''),
            valor_base=_decimal_post(request, 'valor_base'),
            tempo_estimado_horas=_decimal_post(request, 'tempo_estimado_horas'),
        )
        messages.success(request, f'Serviço {servico.nome} cadastrado com sucesso!')
        return redirect('servico_lista')
    return render(request, 'vendas/servico_form.html', {
        'titulo': 'Novo Serviço', 'categoria_choices': ServicoPeca.CATEGORIA_CHOICES
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def servico_editar(request, pk):
    servico = get_object_or_404(ServicoPeca, pk=pk)
    if request.method == 'POST':
        servico.nome = request.POST['nome']
        servico.categoria = request.POST.get('categoria', 'OUTROS')
        servico.descricao = request.POST.get('descricao', '')
        servico.valor_base = _decimal_post(request, 'valor_base')
        servico.tempo_estimado_horas = _decimal_post(request, 'tempo_estimado_horas')
        servico.ativo = request.POST.get('ativo') == 'on'
        servico.save()
        messages.success(request, 'Serviço atualizado com sucesso!')
        return redirect('servico_lista')
    return render(request, 'vendas/servico_form.html', {
        'titulo': 'Editar Serviço', 'obj': servico, 'categoria_choices': ServicoPeca.CATEGORIA_CHOICES
    })


# ─── Materiais ───────────────────────────────────────────────────────────────

@login_required
def material_lista(request):
    q = request.GET.get('q', '')
    materiais = Material.objects.filter(ativo=True)
    if q:
        materiais = materiais.filter(Q(nome__icontains=q) | Q(codigo__icontains=q) | Q(descricao__icontains=q))
    page = Paginator(materiais, 20).get_page(request.GET.get('page'))
    return render(request, 'vendas/material_lista.html', {'page': page, 'q': q})


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def material_novo(request):
    if request.method == 'POST':
        unidade = request.POST.get('unidade', 'UN') or 'UN'
        if unidade not in dict(Material.UNIDADE_CHOICES):
            unidade = 'UN'
        material = Material.objects.create(
            nome=request.POST['nome'],
            descricao=request.POST.get('descricao', ''),
            unidade=unidade,
            estoque_atual=_decimal_post(request, 'estoque_atual'),
            estoque_minimo=_decimal_post(request, 'estoque_minimo'),
            valor_unitario=_decimal_post(request, 'valor_unitario'),
        )
        messages.success(request, f'Material/peça {material.nome} cadastrado com sucesso!')
        return redirect('material_lista')
    return render(request, 'vendas/material_form.html', {
        'titulo': 'Novo Material/Peça', 'unidade_choices': Material.UNIDADE_CHOICES
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def material_editar(request, pk):
    material = get_object_or_404(Material, pk=pk)
    if request.method == 'POST':
        unidade = request.POST.get('unidade', 'UN') or 'UN'
        if unidade not in dict(Material.UNIDADE_CHOICES):
            unidade = 'UN'
        material.nome = request.POST['nome']
        material.descricao = request.POST.get('descricao', '')
        material.unidade = unidade
        material.estoque_atual = _decimal_post(request, 'estoque_atual')
        material.estoque_minimo = _decimal_post(request, 'estoque_minimo')
        material.valor_unitario = _decimal_post(request, 'valor_unitario')
        material.ativo = request.POST.get('ativo') == 'on'
        material.save()
        messages.success(request, 'Material/peça atualizado com sucesso!')
        return redirect('material_lista')
    return render(request, 'vendas/material_form.html', {
        'titulo': 'Editar Material/Peça', 'obj': material, 'unidade_choices': Material.UNIDADE_CHOICES
    })


# ─── Usuários ────────────────────────────────────────────────────────────────

@exigir_perfil(PERFIL_GERENTE)
def usuario_lista(request):
    usuarios = User.objects.prefetch_related('groups').order_by('username')
    return render(request, 'vendas/usuario_lista.html', {
        'usuarios': usuarios,
        'perfis': [PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO],
    })


@exigir_perfil(PERFIL_GERENTE)
def usuario_novo(request):
    perfis = [PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO]
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        perfil = request.POST.get('perfil', PERFIL_PRODUCAO)
        if not username or not password:
            messages.error(request, 'Informe usuário e senha.')
            return redirect('usuario_novo')
        if User.objects.filter(username=username).exists():
            messages.error(request, 'Já existe um usuário com este login.')
            return redirect('usuario_novo')
        if perfil not in perfis:
            perfil = PERFIL_PRODUCAO
        usuario = User.objects.create_user(
            username=username, password=password,
            first_name=request.POST.get('first_name', ''),
            email=request.POST.get('email', ''),
        )
        grupo = Group.objects.get(name=perfil)
        usuario.groups.set([grupo])
        usuario.is_staff = perfil == PERFIL_GERENTE
        usuario.save()
        messages.success(request, f'Usuário {usuario.username} criado como {perfil}.')
        return redirect('usuario_lista')
    return render(request, 'vendas/usuario_form.html', {'perfis': perfis, 'titulo': 'Novo Usuário'})


@exigir_perfil(PERFIL_GERENTE)
def usuario_editar(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    perfis = [PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO]
    if request.method == 'POST':
        perfil = request.POST.get('perfil', PERFIL_PRODUCAO)
        if perfil not in perfis:
            perfil = PERFIL_PRODUCAO
        usuario.first_name = request.POST.get('first_name', '')
        usuario.email = request.POST.get('email', '')
        usuario.is_active = request.POST.get('is_active') == 'on'
        usuario.is_staff = perfil == PERFIL_GERENTE
        senha = request.POST.get('password', '')
        if senha:
            usuario.set_password(senha)
        usuario.save()
        usuario.groups.set([Group.objects.get(name=perfil)])
        messages.success(request, f'Usuário {usuario.username} atualizado.')
        return redirect('usuario_lista')
    perfil_atual = usuario.groups.filter(name__in=perfis).first()
    return render(request, 'vendas/usuario_form.html', {
        'obj': usuario,
        'perfil_atual': perfil_atual.name if perfil_atual else '',
        'perfis': perfis,
        'titulo': 'Editar Usuário',
    })


# ─── Backup e exportações ────────────────────────────────────────────────────

@exigir_perfil(PERFIL_GERENTE)
def backup_sistema(request):
    from django.conf import settings
    engine = settings.DATABASES['default']['ENGINE']
    banco_tipo = 'PostgreSQL' if 'postgresql' in engine else 'SQLite'
    return render(request, 'vendas/backup_sistema.html', {'banco_tipo': banco_tipo})


@exigir_perfil(PERFIL_GERENTE)
def backup_banco(request):
    from django.conf import settings
    db_config = settings.DATABASES['default']
    engine = db_config['ENGINE']
    agora = timezone.localtime().strftime('%Y%m%d_%H%M%S')
    if 'postgresql' in engine:
        pg_dump = shutil.which('pg_dump')
        if not pg_dump:
            messages.error(request, 'pg_dump não encontrado no servidor.')
            return redirect('backup_sistema')
        env = os.environ.copy()
        if db_config.get('PASSWORD'):
            env['PGPASSWORD'] = str(db_config.get('PASSWORD'))
        comando = [
            pg_dump,
            '--host', str(db_config.get('HOST') or 'localhost'),
            '--port', str(db_config.get('PORT') or '5432'),
            '--username', str(db_config.get('USER') or ''),
            '--dbname', str(db_config.get('NAME') or ''),
            '--format', 'plain', '--no-owner', '--no-privileges',
        ]
        try:
            resultado = subprocess.run(comando, check=True, capture_output=True, env=env, timeout=120)
        except subprocess.CalledProcessError as exc:
            erro = (exc.stderr or b'').decode('utf-8', errors='ignore')[:250]
            messages.error(request, f'Não foi possível gerar backup PostgreSQL. {erro}')
            return redirect('backup_sistema')
        except subprocess.TimeoutExpired:
            messages.error(request, 'Tempo esgotado ao gerar backup PostgreSQL.')
            return redirect('backup_sistema')
        response = HttpResponse(resultado.stdout, content_type='application/sql')
        response['Content-Disposition'] = f'attachment; filename="backup_sisbastos_os_{agora}.sql"'
        return response
    db_path = db_config['NAME']
    if not os.path.exists(db_path):
        messages.error(request, 'Banco de dados não encontrado para backup.')
        return redirect('backup_sistema')
    with open(db_path, 'rb') as arquivo:
        response = HttpResponse(arquivo.read(), content_type='application/octet-stream')
    response['Content-Disposition'] = f'attachment; filename="backup_sisbastos_os_{agora}.sqlite3"'
    return response


@exigir_perfil(PERFIL_GERENTE)
def exportar_clientes_csv(request):
    clientes = Cliente.objects.order_by('codigo')
    return _csv_response('clientes.csv', ['Codigo', 'Nome', 'Documento', 'Responsavel', 'Telefone', 'Email', 'Endereco', 'Cidade'], [
        [c.codigo, c.nome, c.documento, c.responsavel, c.telefone, c.email, c.endereco, c.cidade]
        for c in clientes
    ])


@exigir_perfil(PERFIL_GERENTE)
def exportar_ordens_csv(request):
    ordens = OrdemServico.objects.select_related('cliente', 'servico').order_by('-data_abertura')
    return _csv_response('ordens_servico.csv', ['OS', 'Cliente', 'Servico', 'Status', 'Prioridade', 'Abertura', 'Prazo', 'Total', 'Pago', 'Pendente'], [
        [o.numero, o.cliente.nome, o.titulo, o.get_status_display(), o.get_prioridade_display(), o.data_abertura.strftime('%d/%m/%Y'), o.prazo_entrega.strftime('%d/%m/%Y') if o.prazo_entrega else '', o.valor_total, o.saldo_pago, o.saldo_pendente]
        for o in ordens
    ])


@exigir_perfil(PERFIL_GERENTE)
def exportar_pagamentos_csv(request):
    pagamentos = Pagamento.objects.select_related('ordem', 'ordem__cliente').order_by('-data_pagamento')
    return _csv_response('pagamentos.csv', ['Data', 'Vencimento', 'OS', 'Cliente', 'Forma', 'Parcelas', 'Status', 'Valor', 'NF'], [
        [p.data_pagamento.strftime('%d/%m/%Y'), p.data_vencimento.strftime('%d/%m/%Y') if p.data_vencimento else '', p.ordem.numero, p.ordem.cliente.nome, p.get_forma_pagamento_display(), p.parcelas, p.get_status_display(), p.valor, p.numero_nota_fiscal]
        for p in pagamentos
    ])


@exigir_perfil(PERFIL_GERENTE)
def exportar_materiais_csv(request):
    materiais = Material.objects.order_by('codigo')
    return _csv_response('materiais.csv', ['Codigo', 'Material', 'Unidade', 'Estoque', 'Estoque Minimo', 'Valor Unitario', 'Ativo'], [
        [m.codigo, m.nome, m.get_unidade_display(), m.estoque_atual, m.estoque_minimo, m.valor_unitario, 'Sim' if m.ativo else 'Nao']
        for m in materiais
    ])


# ─── Módulo legado: Compradores, Produtos, Estoque, Vendas ───────────────────
# Views do sistema de distribuidora mantidas para compatibilidade com urls.py

@login_required
def comprador_lista(request):
    q = request.GET.get('q', '')
    compradores = Comprador.objects.all()
    if q:
        compradores = compradores.filter(
            Q(nome__icontains=q) | Q(cpf__icontains=q) | Q(telefone__icontains=q)
        )
    paginator = Paginator(compradores, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'vendas/comprador_lista.html', {'page': page, 'q': q})


@login_required
def comprador_novo(request):
    if request.method == 'POST':
        try:
            c = Comprador(
                nome=request.POST['nome'],
                cpf=request.POST['cpf'],
                telefone=request.POST.get('telefone', ''),
                email=request.POST.get('email', ''),
                endereco=request.POST.get('endereco', ''),
                cidade=request.POST.get('cidade', ''),
                estado=request.POST.get('estado', ''),
                observacoes=request.POST.get('observacoes', ''),
            )
            c.save()
            messages.success(request, f'Comprador {c.nome} cadastrado com sucesso!')
            return redirect('comprador_lista')
        except Exception as e:
            messages.error(request, f'Erro ao cadastrar: {e}')
    return render(request, 'vendas/comprador_form.html', {'titulo': 'Novo Comprador', 'estados': ESTADOS_BR})


@login_required
def comprador_editar(request, pk):
    c = get_object_or_404(Comprador, pk=pk)
    if request.method == 'POST':
        try:
            c.nome = request.POST['nome']
            c.cpf = request.POST['cpf']
            c.telefone = request.POST.get('telefone', '')
            c.email = request.POST.get('email', '')
            c.endereco = request.POST.get('endereco', '')
            c.cidade = request.POST.get('cidade', '')
            c.estado = request.POST.get('estado', '')
            c.observacoes = request.POST.get('observacoes', '')
            c.save()
            messages.success(request, 'Comprador atualizado com sucesso!')
            return redirect('comprador_lista')
        except Exception as e:
            messages.error(request, f'Erro: {e}')
    return render(request, 'vendas/comprador_form.html', {'titulo': 'Editar Comprador', 'obj': c, 'estados': ESTADOS_BR})


@login_required
def comprador_detalhe(request, pk):
    c = get_object_or_404(Comprador, pk=pk)
    vendas = c.vendas.select_related('forma_pagamento').order_by('-data_venda')
    return render(request, 'vendas/comprador_detalhe.html', {'comprador': c, 'vendas': vendas})


@login_required
def produto_lista(request):
    q = request.GET.get('q', '')
    cat = request.GET.get('categoria', '')
    produtos = Produto.objects.select_related('categoria').filter(ativo=True)
    if q:
        produtos = produtos.filter(Q(nome__icontains=q) | Q(codigo__icontains=q))
    if cat:
        produtos = produtos.filter(categoria_id=cat)
    categorias = Categoria.objects.all()
    paginator = Paginator(produtos, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'vendas/produto_lista.html', {
        'page': page, 'q': q, 'categorias': categorias, 'cat_sel': cat
    })


@login_required
def produto_novo(request):
    categorias = Categoria.objects.all()
    if request.method == 'POST':
        try:
            p = Produto(
                codigo=request.POST['codigo'],
                nome=request.POST['nome'],
                categoria_id=request.POST['categoria'],
                descricao=request.POST.get('descricao', ''),
                unidade=request.POST.get('unidade', 'UN'),
                preco_custo=Decimal(request.POST['preco_custo'].replace(',', '.')),
                preco_venda=Decimal(request.POST['preco_venda'].replace(',', '.')),
                estoque_minimo=Decimal(request.POST.get('estoque_minimo', '0').replace(',', '.')),
            )
            p.save()
            messages.success(request, f'Produto {p.nome} cadastrado com sucesso!')
            return redirect('produto_lista')
        except Exception as e:
            messages.error(request, f'Erro: {e}')
    return render(request, 'vendas/produto_form.html', {'titulo': 'Novo Produto', 'categorias': categorias})


@login_required
def produto_editar(request, pk):
    p = get_object_or_404(Produto, pk=pk)
    categorias = Categoria.objects.all()
    if request.method == 'POST':
        try:
            p.codigo = request.POST['codigo']
            p.nome = request.POST['nome']
            p.categoria_id = request.POST['categoria']
            p.descricao = request.POST.get('descricao', '')
            p.unidade = request.POST.get('unidade', 'UN')
            p.preco_custo = Decimal(request.POST['preco_custo'].replace(',', '.'))
            p.preco_venda = Decimal(request.POST['preco_venda'].replace(',', '.'))
            p.estoque_minimo = Decimal(request.POST.get('estoque_minimo', '0').replace(',', '.'))
            p.save()
            messages.success(request, 'Produto atualizado com sucesso!')
            return redirect('produto_lista')
        except Exception as e:
            messages.error(request, f'Erro: {e}')
    return render(request, 'vendas/produto_form.html', {'titulo': 'Editar Produto', 'obj': p, 'categorias': categorias})


@login_required
def estoque_entrada(request):
    produtos = Produto.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        try:
            with transaction.atomic():
                produto = get_object_or_404(Produto, pk=request.POST['produto'])
                quantidade = Decimal(request.POST['quantidade'].replace(',', '.'))
                preco_custo = Decimal(request.POST['preco_custo'].replace(',', '.'))
                entrada = EntradaEstoque(
                    produto=produto, quantidade=quantidade, preco_custo=preco_custo,
                    fornecedor=request.POST.get('fornecedor', ''),
                    nota_fiscal=request.POST.get('nota_fiscal', ''),
                    observacoes=request.POST.get('observacoes', ''),
                    usuario=request.user,
                )
                entrada.save()
                messages.success(request, f'Entrada de {quantidade} {produto.get_unidade_display()} de "{produto.nome}" registrada! Estoque atual: {produto.estoque_atual}')
                return redirect('estoque_entrada')
        except Exception as e:
            messages.error(request, f'Erro: {e}')
    historico = EntradaEstoque.objects.select_related('produto', 'usuario').order_by('-data_entrada')[:20]
    return render(request, 'vendas/estoque_entrada.html', {'produtos': produtos, 'historico': historico})


@login_required
def estoque_lista(request):
    produtos = Produto.objects.select_related('categoria').filter(ativo=True).order_by('nome')
    return render(request, 'vendas/estoque_lista.html', {'produtos': produtos})


@login_required
def venda_lista(request):
    q = request.GET.get('q', '')
    status = request.GET.get('status', '')
    vendas = Venda.objects.select_related('comprador', 'forma_pagamento').order_by('-data_venda')
    if q:
        vendas = vendas.filter(Q(numero__icontains=q) | Q(comprador__nome__icontains=q))
    if status:
        vendas = vendas.filter(status=status)
    paginator = Paginator(vendas, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'vendas/venda_lista.html', {
        'page': page, 'q': q, 'status_sel': status, 'status_choices': Venda.STATUS_CHOICES
    })


@login_required
def venda_nova(request):
    compradores = Comprador.objects.filter(ativo=True).order_by('nome')
    produtos = Produto.objects.filter(ativo=True, estoque_atual__gt=0).order_by('nome')
    formas_pagamento = FormaPagamento.objects.filter(ativo=True)
    if request.method == 'POST':
        try:
            with transaction.atomic():
                comprador = get_object_or_404(Comprador, pk=request.POST['comprador'])
                forma_pagamento = get_object_or_404(FormaPagamento, pk=request.POST['forma_pagamento'])
                desconto = Decimal(request.POST.get('desconto', '0').replace(',', '.') or '0')
                venda = Venda(
                    numero=Venda.gerar_numero(),
                    comprador=comprador, forma_pagamento=forma_pagamento,
                    desconto=desconto, observacoes=request.POST.get('observacoes', ''),
                    status='PAGO', usuario=request.user,
                )
                venda.save()
                itens = json.loads(request.POST.get('itens_json', '[]'))
                if not itens:
                    raise ValueError('A venda deve ter pelo menos um item.')
                for item_data in itens:
                    produto = get_object_or_404(Produto, pk=item_data['produto_id'])
                    quantidade = Decimal(str(item_data['quantidade']))
                    preco_unitario = Decimal(str(item_data['preco_unitario']))
                    desconto_item = Decimal(str(item_data.get('desconto_item', 0)))
                    if produto.estoque_atual < quantidade:
                        raise ValueError(f'Estoque insuficiente para "{produto.nome}". Disponível: {produto.estoque_atual}')
                    ItemVenda.objects.create(
                        venda=venda, produto=produto, quantidade=quantidade,
                        preco_unitario=preco_unitario, desconto_item=desconto_item,
                    )
                    produto.estoque_atual = F('estoque_atual') - quantidade
                    produto.save()
                venda.calcular_totais()
                messages.success(request, f'Venda #{venda.numero} registrada com sucesso!')
                return redirect('venda_cupom', pk=venda.pk)
        except ValueError as e:
            messages.error(request, str(e))
        except Exception as e:
            messages.error(request, f'Erro ao registrar venda: {e}')
    return render(request, 'vendas/venda_nova.html', {
        'compradores': compradores, 'produtos': produtos, 'formas_pagamento': formas_pagamento,
    })


@login_required
def venda_detalhe(request, pk):
    venda = get_object_or_404(Venda.objects.select_related('comprador', 'forma_pagamento', 'usuario'), pk=pk)
    itens = venda.itens.select_related('produto')
    return render(request, 'vendas/venda_detalhe.html', {'venda': venda, 'itens': itens})


@login_required
def venda_cancelar(request, pk):
    venda = get_object_or_404(Venda, pk=pk)
    if request.method == 'POST' and venda.status != 'CANCELADO':
        with transaction.atomic():
            for item in venda.itens.select_related('produto'):
                item.produto.estoque_atual = F('estoque_atual') + item.quantidade
                item.produto.save()
            venda.status = 'CANCELADO'
            venda.save()
            messages.success(request, f'Venda #{venda.numero} cancelada. Estoque revertido.')
    return redirect('venda_detalhe', pk=pk)


@login_required
def venda_cupom(request, pk):
    venda = get_object_or_404(Venda.objects.select_related('comprador', 'forma_pagamento'), pk=pk)
    itens = venda.itens.select_related('produto')
    return render(request, 'vendas/venda_cupom.html', {'venda': venda, 'itens': itens})


@login_required
def venda_cupom_pdf(request, pk):
    from ..cupom import gerar_cupom_pdf
    venda = get_object_or_404(Venda.objects.select_related('comprador', 'forma_pagamento'), pk=pk)
    itens = venda.itens.select_related('produto')
    venda.cupom_emitido = True
    venda.save()
    pdf_buffer = gerar_cupom_pdf(venda, itens)
    response = HttpResponse(pdf_buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="cupom_venda_{venda.numero}.pdf"'
    return response


@login_required
def api_produto(request, pk):
    try:
        p = Produto.objects.get(pk=pk, ativo=True)
        return JsonResponse({
            'id': p.id, 'codigo': p.codigo, 'nome': p.nome,
            'preco_venda': float(p.preco_venda),
            'estoque_atual': float(p.estoque_atual),
            'unidade': p.get_unidade_display(),
        })
    except Produto.DoesNotExist:
        return JsonResponse({'erro': 'Produto não encontrado'}, status=404)


@login_required
def api_produtos_busca(request):
    q = request.GET.get('q', '')
    produtos = Produto.objects.filter(ativo=True, estoque_atual__gt=0)
    if q:
        produtos = produtos.filter(Q(nome__icontains=q) | Q(codigo__icontains=q))
    data = [{
        'id': p.id, 'codigo': p.codigo, 'nome': p.nome,
        'preco_venda': float(p.preco_venda),
        'estoque_atual': float(p.estoque_atual),
        'unidade': p.get_unidade_display(),
    } for p in produtos[:20]]
    return JsonResponse({'produtos': data})


@login_required
def relatorio_vendas(request):
    produtos_ranking = ItemVenda.objects.filter(venda__status='PAGO').values(
        'produto__id', 'produto__nome', 'produto__categoria__nome'
    ).annotate(
        total_quantidade=Sum('quantidade'), total_receita=Sum('subtotal'),
        total_vendas=Count('venda', distinct=True)
    ).order_by('-total_quantidade')[:20]
    compradores_ranking = Comprador.objects.filter(vendas__status='PAGO').annotate(
        total_gasto=Sum('vendas__total'),
        qtd_compras=Count('vendas', filter=Q(vendas__status='PAGO'))
    ).order_by('-total_gasto')[:20]
    por_pagamento = Venda.objects.filter(status='PAGO').values('forma_pagamento__nome').annotate(
        total=Sum('total'), qtd=Count('id')
    ).order_by('-total')
    totais = Venda.objects.filter(status='PAGO').aggregate(total_geral=Sum('total'), qtd_vendas=Count('id'))
    return render(request, 'vendas/relatorio_vendas.html', {
        'produtos_ranking': produtos_ranking,
        'compradores_ranking': compradores_ranking,
        'por_pagamento': por_pagamento,
        'totais': totais,
    })
