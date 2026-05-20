from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.models import User, Group
from django.contrib import messages
from django.db.models import Sum, Count, Q, F
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET
from django.utils import timezone
from django.core.paginator import Paginator
from decimal import Decimal, InvalidOperation
from functools import wraps
import json
import re
import urllib.error
import urllib.request

from .models import (
    Comprador, Produto, Categoria, EntradaEstoque,
    Venda, ItemVenda, FormaPagamento,
    Cliente, ServicoPeca, Material, OrdemServico, OrdemServicoItem, OrdemServicoMaterial, Pagamento
)


# ─── Autenticação ────────────────────────────────────────────────────────────

PERFIL_GERENTE = 'Gerente'
PERFIL_FINANCEIRO = 'Financeiro'
PERFIL_PRODUCAO = 'Produção'


def usuario_tem_perfil(user, *perfis):
    if user.is_superuser:
        return True
    return user.groups.filter(name__in=perfis).exists()


def exigir_perfil(*perfis):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapper(request, *args, **kwargs):
            if usuario_tem_perfil(request.user, *perfis):
                return view_func(request, *args, **kwargs)
            messages.error(request, 'Você não tem permissão para acessar esta função.')
            return redirect('dashboard')
        return wrapper
    return decorator


def desconto_permitido(request, desconto):
    if usuario_tem_perfil(request.user, PERFIL_PRODUCAO) and not usuario_tem_perfil(request.user, PERFIL_GERENTE):
        return desconto <= Decimal('3.00')
    return True

def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect('dashboard')
        messages.error(request, 'Usuário ou senha inválidos.')
    return render(request, 'vendas/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


# ─── Dashboard ───────────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    hoje = timezone.now().date()
    mes_atual = timezone.now().month
    ano_atual = timezone.now().year

    vendas_hoje = Venda.objects.filter(
        data_venda__date=hoje, status='PAGO'
    ).aggregate(total=Sum('total'), qtd=Count('id'))

    vendas_mes = Venda.objects.filter(
        data_venda__month=mes_atual,
        data_venda__year=ano_atual,
        status='PAGO'
    ).aggregate(total=Sum('total'), qtd=Count('id'))

    # Top 5 bebidas mais vendidas
    top_produtos = ItemVenda.objects.filter(
        venda__status='PAGO'
    ).values(
        'produto__nome', 'produto__id'
    ).annotate(
        total_vendido=Sum('quantidade'),
        receita=Sum('subtotal')
    ).order_by('-total_vendido')[:5]

    # Top 5 compradores
    top_compradores = Comprador.objects.filter(
        vendas__status='PAGO'
    ).annotate(
        total_gasto=Sum('vendas__total'),
        qtd_compras=Count('vendas')
    ).order_by('-total_gasto')[:5]

    # Estoque baixo
    estoque_baixo = Produto.objects.filter(
        ativo=True,
        estoque_atual__lte=F('estoque_minimo')
    ).order_by('estoque_atual')[:10]

    # Últimas vendas
    ultimas_vendas = Venda.objects.select_related(
        'comprador', 'forma_pagamento'
    ).order_by('-data_venda')[:8]

    context = {
        'vendas_hoje': vendas_hoje,
        'vendas_mes': vendas_mes,
        'top_produtos': top_produtos,
        'top_compradores': top_compradores,
        'estoque_baixo': estoque_baixo,
        'ultimas_vendas': ultimas_vendas,
        'total_compradores': Comprador.objects.filter(ativo=True).count(),
        'total_produtos': Produto.objects.filter(ativo=True).count(),
    }
    return render(request, 'vendas/dashboard.html', context)


# ─── Compradores ─────────────────────────────────────────────────────────────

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


ESTADOS_BR = ['AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC','SP','SE','TO']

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


# ─── Produtos ────────────────────────────────────────────────────────────────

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
    return render(request, 'vendas/produto_form.html', {
        'titulo': 'Novo Produto', 'categorias': categorias
    })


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
    return render(request, 'vendas/produto_form.html', {
        'titulo': 'Editar Produto', 'obj': p, 'categorias': categorias
    })


# ─── Estoque ─────────────────────────────────────────────────────────────────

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
                    produto=produto,
                    quantidade=quantidade,
                    preco_custo=preco_custo,
                    fornecedor=request.POST.get('fornecedor', ''),
                    nota_fiscal=request.POST.get('nota_fiscal', ''),
                    observacoes=request.POST.get('observacoes', ''),
                    usuario=request.user,
                )
                entrada.save()
                messages.success(
                    request,
                    f'Entrada de {quantidade} {produto.get_unidade_display()} de "{produto.nome}" registrada! '
                    f'Estoque atual: {produto.estoque_atual}'
                )
                return redirect('estoque_entrada')
        except Exception as e:
            messages.error(request, f'Erro: {e}')

    historico = EntradaEstoque.objects.select_related(
        'produto', 'usuario'
    ).order_by('-data_entrada')[:20]

    return render(request, 'vendas/estoque_entrada.html', {
        'produtos': produtos,
        'historico': historico,
    })


@login_required
def estoque_lista(request):
    produtos = Produto.objects.select_related('categoria').filter(ativo=True).order_by('nome')
    return render(request, 'vendas/estoque_lista.html', {'produtos': produtos})


# ─── Vendas ──────────────────────────────────────────────────────────────────

@login_required
def venda_lista(request):
    q = request.GET.get('q', '')
    status = request.GET.get('status', '')
    vendas = Venda.objects.select_related('comprador', 'forma_pagamento').order_by('-data_venda')
    if q:
        vendas = vendas.filter(
            Q(numero__icontains=q) | Q(comprador__nome__icontains=q)
        )
    if status:
        vendas = vendas.filter(status=status)
    paginator = Paginator(vendas, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'vendas/venda_lista.html', {
        'page': page, 'q': q, 'status_sel': status,
        'status_choices': Venda.STATUS_CHOICES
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
                observacoes = request.POST.get('observacoes', '')

                # Cria a venda
                venda = Venda(
                    numero=Venda.gerar_numero(),
                    comprador=comprador,
                    forma_pagamento=forma_pagamento,
                    desconto=desconto,
                    observacoes=observacoes,
                    status='PAGO',
                    usuario=request.user,
                )
                venda.save()

                # Processa itens (vêm como JSON)
                itens_json = request.POST.get('itens_json', '[]')
                itens = json.loads(itens_json)

                if not itens:
                    raise ValueError('A venda deve ter pelo menos um item.')

                for item_data in itens:
                    produto = get_object_or_404(Produto, pk=item_data['produto_id'])
                    quantidade = Decimal(str(item_data['quantidade']))
                    preco_unitario = Decimal(str(item_data['preco_unitario']))
                    desconto_item = Decimal(str(item_data.get('desconto_item', 0)))

                    if produto.estoque_atual < quantidade:
                        raise ValueError(
                            f'Estoque insuficiente para "{produto.nome}". '
                            f'Disponível: {produto.estoque_atual}'
                        )

                    ItemVenda.objects.create(
                        venda=venda,
                        produto=produto,
                        quantidade=quantidade,
                        preco_unitario=preco_unitario,
                        desconto_item=desconto_item,
                    )

                    # Baixa estoque
                    produto.estoque_atual = F('estoque_atual') - quantidade
                    produto.save()

                # Calcula totais
                venda.calcular_totais()

                messages.success(request, f'Venda #{venda.numero} registrada com sucesso!')
                return redirect('venda_cupom', pk=venda.pk)

        except ValueError as e:
            messages.error(request, str(e))
        except Exception as e:
            messages.error(request, f'Erro ao registrar venda: {e}')

    return render(request, 'vendas/venda_nova.html', {
        'compradores': compradores,
        'produtos': produtos,
        'formas_pagamento': formas_pagamento,
    })


@login_required
def venda_detalhe(request, pk):
    venda = get_object_or_404(
        Venda.objects.select_related('comprador', 'forma_pagamento', 'usuario'),
        pk=pk
    )
    itens = venda.itens.select_related('produto')
    return render(request, 'vendas/venda_detalhe.html', {'venda': venda, 'itens': itens})


@login_required
def venda_cancelar(request, pk):
    venda = get_object_or_404(Venda, pk=pk)
    if request.method == 'POST' and venda.status != 'CANCELADO':
        with transaction.atomic():
            # Devolve estoque
            for item in venda.itens.select_related('produto'):
                item.produto.estoque_atual = F('estoque_atual') + item.quantidade
                item.produto.save()
            venda.status = 'CANCELADO'
            venda.save()
            messages.success(request, f'Venda #{venda.numero} cancelada. Estoque revertido.')
    return redirect('venda_detalhe', pk=pk)


@login_required
def venda_cupom(request, pk):
    """Exibe o cupom na tela"""
    venda = get_object_or_404(
        Venda.objects.select_related('comprador', 'forma_pagamento'),
        pk=pk
    )
    itens = venda.itens.select_related('produto')
    return render(request, 'vendas/venda_cupom.html', {'venda': venda, 'itens': itens})


@login_required
def venda_cupom_pdf(request, pk):
    """Gera e retorna o cupom em PDF"""
    from .cupom import gerar_cupom_pdf

    venda = get_object_or_404(
        Venda.objects.select_related('comprador', 'forma_pagamento'),
        pk=pk
    )
    itens = venda.itens.select_related('produto')
    venda.cupom_emitido = True
    venda.save()

    pdf_buffer = gerar_cupom_pdf(venda, itens)
    response = HttpResponse(pdf_buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="cupom_venda_{venda.numero}.pdf"'
    return response


# ─── API para busca de produto no PDV ────────────────────────────────────────

@login_required
def api_produto(request, pk):
    try:
        p = Produto.objects.get(pk=pk, ativo=True)
        return JsonResponse({
            'id': p.id,
            'codigo': p.codigo,
            'nome': p.nome,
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
        'id': p.id,
        'codigo': p.codigo,
        'nome': p.nome,
        'preco_venda': float(p.preco_venda),
        'estoque_atual': float(p.estoque_atual),
        'unidade': p.get_unidade_display(),
    } for p in produtos[:20]]
    return JsonResponse({'produtos': data})


# ─── Relatórios ──────────────────────────────────────────────────────────────

@login_required
def relatorio_vendas(request):
    """Relatório com bebidas mais vendidas e compradores que mais compram"""
    # Produtos mais vendidos
    produtos_ranking = ItemVenda.objects.filter(
        venda__status='PAGO'
    ).values(
        'produto__id', 'produto__nome', 'produto__categoria__nome'
    ).annotate(
        total_quantidade=Sum('quantidade'),
        total_receita=Sum('subtotal'),
        total_vendas=Count('venda', distinct=True)
    ).order_by('-total_quantidade')[:20]

    # Compradores que mais compram
    compradores_ranking = Comprador.objects.filter(
        vendas__status='PAGO'
    ).annotate(
        total_gasto=Sum('vendas__total'),
        qtd_compras=Count('vendas', filter=Q(vendas__status='PAGO'))
    ).order_by('-total_gasto')[:20]

    # Vendas por forma de pagamento
    por_pagamento = Venda.objects.filter(status='PAGO').values(
        'forma_pagamento__nome'
    ).annotate(
        total=Sum('total'),
        qtd=Count('id')
    ).order_by('-total')

    # Totais gerais
    totais = Venda.objects.filter(status='PAGO').aggregate(
        total_geral=Sum('total'),
        qtd_vendas=Count('id')
    )

    return render(request, 'vendas/relatorio_vendas.html', {
        'produtos_ranking': produtos_ranking,
        'compradores_ranking': compradores_ranking,
        'por_pagamento': por_pagamento,
        'totais': totais,
    })


# ─── Gestão de Tornearia ────────────────────────────────────────────────────

def _decimal_post(request, campo, padrao='0'):
    valor = request.POST.get(campo, padrao) or padrao
    return _decimal_valor(valor, padrao)


def _decimal_valor(valor, padrao='0'):
    texto = str(valor or padrao).strip()
    texto = re.sub(r'[^\d,.\-]', '', texto)
    if not texto or texto in ['-', ',', '.']:
        texto = str(padrao)

    if ',' in texto and '.' in texto:
        if texto.rfind(',') > texto.rfind('.'):
            texto = texto.replace('.', '').replace(',', '.')
        else:
            texto = texto.replace(',', '')
    elif ',' in texto:
        texto = texto.replace('.', '').replace(',', '.')

    try:
        return Decimal(texto)
    except InvalidOperation:
        return Decimal(str(padrao))


@login_required
def dashboard(request):
    hoje = timezone.localdate()
    mes_atual = hoje.month
    ano_atual = hoje.year

    ordens_abertas = OrdemServico.objects.exclude(status__in=['ENTREGUE', 'CANCELADO'])
    faturamento_mes = OrdemServico.objects.filter(
        data_abertura__month=mes_atual,
        data_abertura__year=ano_atual,
    ).exclude(status='CANCELADO').aggregate(total=Sum('valor_total'), qtd=Count('id'))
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
        'total_servicos': ServicoPeca.objects.filter(ativo=True).count(),
        'total_materiais': Material.objects.filter(ativo=True).count(),
        'proximas_ordens': ordens_abertas.select_related('cliente', 'servico').order_by('prazo_entrega', '-data_abertura')[:8],
        'ultimas_ordens': OrdemServico.objects.select_related('cliente', 'servico').order_by('-data_abertura')[:8],
        'produtividade': produtividade,
    }
    return render(request, 'vendas/dashboard.html', context)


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
        cliente = Cliente.objects.create(
            nome=request.POST['nome'],
            documento=request.POST.get('documento', ''),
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
    if request.method == 'POST':
        cliente.nome = request.POST['nome']
        cliente.documento = request.POST.get('documento', '')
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
    return render(request, 'vendas/cliente_form.html', {'titulo': 'Editar Cliente', 'obj': cliente})


@login_required
@require_GET
def api_cnpj(request, cnpj):
    cnpj_limpo = re.sub(r'\D', '', cnpj or '')
    if len(cnpj_limpo) != 14:
        return JsonResponse({'erro': 'CNPJ inválido.'}, status=400)

    url = f'https://brasilapi.com.br/api/cnpj/v1/{cnpj_limpo}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'gerenciamento-tornearia'})
        with urllib.request.urlopen(req, timeout=8) as response:
            data = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        status = 404 if exc.code == 404 else 502
        return JsonResponse({'erro': 'CNPJ não encontrado.'}, status=status)
    except Exception:
        return JsonResponse({'erro': 'Não foi possível consultar o CNPJ agora.'}, status=502)

    endereco_partes = [
        data.get('descricao_tipo_de_logradouro'),
        data.get('logradouro'),
        data.get('numero'),
        data.get('complemento'),
        data.get('bairro'),
        data.get('cep'),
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
    ordens = cliente.ordens.select_related('servico').order_by('-data_abertura')
    pagamentos = Pagamento.objects.filter(ordem__cliente=cliente).select_related('ordem')[:20]
    return render(request, 'vendas/cliente_detalhe.html', {'cliente': cliente, 'ordens': ordens, 'pagamentos': pagamentos})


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
            descricao=request.POST.get('descricao', ''),
            valor_base=_decimal_post(request, 'valor_base'),
            tempo_estimado_horas=_decimal_post(request, 'tempo_estimado_horas'),
        )
        messages.success(request, f'Serviço/peça {servico.nome} cadastrado com sucesso!')
        return redirect('servico_lista')
    return render(request, 'vendas/servico_form.html', {'titulo': 'Novo Serviço/Peça'})


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def servico_editar(request, pk):
    servico = get_object_or_404(ServicoPeca, pk=pk)
    if request.method == 'POST':
        servico.nome = request.POST['nome']
        servico.descricao = request.POST.get('descricao', '')
        servico.valor_base = _decimal_post(request, 'valor_base')
        servico.tempo_estimado_horas = _decimal_post(request, 'tempo_estimado_horas')
        servico.ativo = request.POST.get('ativo') == 'on'
        servico.save()
        messages.success(request, 'Serviço/peça atualizado com sucesso!')
        return redirect('servico_lista')
    return render(request, 'vendas/servico_form.html', {'titulo': 'Editar Serviço/Peça', 'obj': servico})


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
        messages.success(request, f'Material {material.nome} cadastrado com sucesso!')
        return redirect('material_lista')
    return render(request, 'vendas/material_form.html', {'titulo': 'Novo Material', 'unidade_choices': Material.UNIDADE_CHOICES})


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
        messages.success(request, 'Material atualizado com sucesso!')
        return redirect('material_lista')
    return render(request, 'vendas/material_form.html', {'titulo': 'Editar Material', 'obj': material, 'unidade_choices': Material.UNIDADE_CHOICES})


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
        'page': page,
        'q': q,
        'status_sel': status,
        'prioridade_sel': prioridade,
        'status_choices': OrdemServico.STATUS_CHOICES,
        'prioridade_choices': OrdemServico.PRIORIDADE_CHOICES,
    })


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
            ordem=ordem,
            servico=servico,
            descricao=descricoes[index] if index < len(descricoes) else '',
            quantidade=quantidade,
            valor_unitario=valor_unitario,
        )

    if not ordem.itens_servico.exists():
        OrdemServicoItem.objects.create(
            ordem=ordem,
            servico=ordem.servico,
            descricao=ordem.titulo,
            quantidade=Decimal('1'),
            valor_unitario=ordem.servico.valor_base,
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
            ordem=ordem,
            material=material,
            descricao=materiais_descricoes[index] if index < len(materiais_descricoes) else '',
            quantidade=quantidade,
            valor_unitario=valor_unitario,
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


def _validar_desconto_ordem(request, servico_padrao):
    desconto = _decimal_post(request, 'desconto')
    if not usuario_tem_perfil(request.user, PERFIL_PRODUCAO) or usuario_tem_perfil(request.user, PERFIL_GERENTE):
        return True

    valor_servicos = _valor_servicos_post(request, servico_padrao)
    custo_material = _valor_materiais_post(request)
    custo_terceiros = _decimal_post(request, 'custo_terceiros')
    margem = _decimal_post(request, 'margem_percentual', '30')
    base = valor_servicos + custo_material + custo_terceiros
    total_com_margem = base + (base * margem / Decimal('100'))
    limite = total_com_margem * Decimal('0.03')
    return desconto <= limite


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_nova(request):
    clientes = Cliente.objects.filter(ativo=True).order_by('nome')
    servicos = ServicoPeca.objects.filter(ativo=True).order_by('nome')
    materiais = Material.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        cliente_id = request.POST.get('cliente')
        if not cliente_id:
            messages.error(request, 'Selecione um cliente válido para a ordem de serviço.')
            return redirect('ordem_nova')

        servico_padrao = get_object_or_404(ServicoPeca, pk=request.POST['servico'])
        if not _validar_desconto_ordem(request, servico_padrao):
            messages.error(request, 'Usuário de Produção pode conceder desconto máximo de 3% no orçamento.')
            return redirect('ordem_nova')

        forma_orcamento = request.POST.get('forma_pagamento_orcamento', 'A_VISTA')
        parcelas_orcamento = int(request.POST.get('parcelas_orcamento') or 1)
        if forma_orcamento not in ['CARTAO', 'BOLETO']:
            parcelas_orcamento = 1
        parcelas_orcamento = max(1, min(parcelas_orcamento, 3))

        ordem = OrdemServico(
            numero=OrdemServico.gerar_numero(),
            cliente_id=cliente_id,
            servico=servico_padrao,
            titulo=request.POST['titulo'],
            status=request.POST.get('status', 'ORCAMENTO'),
            prioridade=request.POST.get('prioridade', 'NORMAL'),
            prazo_entrega=request.POST.get('prazo_entrega') or None,
            medidas=request.POST.get('medidas', ''),
            observacoes_tecnicas=request.POST.get('observacoes_tecnicas', ''),
            custo_material=_valor_materiais_post(request),
            custo_mao_obra=Decimal('0.00'),
            custo_terceiros=_decimal_post(request, 'custo_terceiros'),
            margem_percentual=_decimal_post(request, 'margem_percentual', '30'),
            desconto=_decimal_post(request, 'desconto'),
            forma_pagamento_orcamento=forma_orcamento,
            parcelas_orcamento=parcelas_orcamento,
            usuario=request.user,
        )
        if request.FILES.get('desenho_referencia'):
            ordem.desenho_referencia = request.FILES['desenho_referencia']
        ordem.save()
        _salvar_itens_ordem(request, ordem)
        messages.success(request, f'Ordem de serviço #{ordem.numero} criada com sucesso!')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/ordem_form.html', {
        'titulo': 'Nova Ordem de Serviço',
        'clientes': clientes,
        'servicos': servicos,
        'materiais': materiais,
        'status_choices': OrdemServico.STATUS_CHOICES,
        'prioridade_choices': OrdemServico.PRIORIDADE_CHOICES,
        'forma_orcamento_choices': OrdemServico.FORMA_ORCAMENTO_CHOICES,
        'parcelas_opcoes': range(1, 4),
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_editar(request, pk):
    ordem = get_object_or_404(OrdemServico, pk=pk)
    if ordem.pagamento_registrado:
        messages.warning(request, f'A OS #{ordem.numero} possui pagamento registrado. Exclua o pagamento antes de modificar a ordem.')
        return redirect('ordem_detalhe', pk=ordem.pk)

    clientes = Cliente.objects.filter(ativo=True).order_by('nome')
    servicos = ServicoPeca.objects.filter(ativo=True).order_by('nome')
    materiais = Material.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        cliente_id = request.POST.get('cliente')
        if not cliente_id:
            messages.error(request, 'Selecione um cliente válido para a ordem de serviço.')
            return redirect('ordem_editar', pk=ordem.pk)

        servico_padrao = get_object_or_404(ServicoPeca, pk=request.POST['servico'])
        if not _validar_desconto_ordem(request, servico_padrao):
            messages.error(request, 'Usuário de Produção pode conceder desconto máximo de 3% no orçamento.')
            return redirect('ordem_editar', pk=ordem.pk)

        forma_orcamento = request.POST.get('forma_pagamento_orcamento', 'A_VISTA')
        parcelas_orcamento = int(request.POST.get('parcelas_orcamento') or 1)
        if forma_orcamento not in ['CARTAO', 'BOLETO']:
            parcelas_orcamento = 1
        parcelas_orcamento = max(1, min(parcelas_orcamento, 3))

        ordem.cliente_id = cliente_id
        ordem.servico = servico_padrao
        ordem.titulo = request.POST['titulo']
        ordem.status = request.POST.get('status', 'ORCAMENTO')
        ordem.prioridade = request.POST.get('prioridade', 'NORMAL')
        ordem.prazo_entrega = request.POST.get('prazo_entrega') or None
        ordem.medidas = request.POST.get('medidas', '')
        ordem.observacoes_tecnicas = request.POST.get('observacoes_tecnicas', '')
        ordem.custo_material = _valor_materiais_post(request)
        ordem.custo_mao_obra = Decimal('0.00')
        ordem.custo_terceiros = _decimal_post(request, 'custo_terceiros')
        ordem.margem_percentual = _decimal_post(request, 'margem_percentual', '30')
        ordem.desconto = _decimal_post(request, 'desconto')
        ordem.forma_pagamento_orcamento = forma_orcamento
        ordem.parcelas_orcamento = parcelas_orcamento
        if request.FILES.get('desenho_referencia'):
            ordem.desenho_referencia = request.FILES['desenho_referencia']
        ordem.save()
        _salvar_itens_ordem(request, ordem)
        messages.success(request, 'Ordem de serviço atualizada com sucesso!')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/ordem_form.html', {
        'titulo': 'Editar Ordem de Serviço',
        'obj': ordem,
        'clientes': clientes,
        'servicos': servicos,
        'materiais': materiais,
        'status_choices': OrdemServico.STATUS_CHOICES,
        'prioridade_choices': OrdemServico.PRIORIDADE_CHOICES,
        'forma_orcamento_choices': OrdemServico.FORMA_ORCAMENTO_CHOICES,
        'parcelas_opcoes': range(1, 4),
    })


@login_required
def ordem_detalhe(request, pk):
    ordem = get_object_or_404(OrdemServico.objects.select_related('cliente', 'servico', 'usuario'), pk=pk)
    pagamentos = ordem.pagamentos.all()
    return render(request, 'vendas/ordem_detalhe.html', {'ordem': ordem, 'pagamentos': pagamentos})


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO)
def ordem_orcamento_pdf(request, pk):
    from .orcamento_pdf import gerar_orcamento_pdf

    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'servico', 'usuario'),
        pk=pk,
    )
    pdf = gerar_orcamento_pdf(ordem)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="orcamento_OS_{ordem.numero}.pdf"'
    return response


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_novo(request, ordem_pk=None):
    status_prontos_pagamento = ['FINALIZADO', 'ENTREGUE']
    ordens = [
        ordem for ordem in OrdemServico.objects.filter(status__in=status_prontos_pagamento).select_related('cliente').order_by('-data_abertura')
        if not ordem.pagamento_quitado and not ordem.pagamentos.filter(status='PENDENTE').exists()
    ]
    ordem_inicial = get_object_or_404(OrdemServico, pk=ordem_pk) if ordem_pk else None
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

        valor = _decimal_post(request, 'valor')
        if valor <= Decimal('0.00'):
            messages.error(request, 'Informe um valor de pagamento maior que zero.')
            return redirect('pagamento_ordem_novo', ordem_pk=ordem.pk)
        if valor > ordem.saldo_pendente:
            messages.error(request, f'O valor informado excede o saldo pendente da OS #{ordem.numero}.')
            return redirect('pagamento_ordem_novo', ordem_pk=ordem.pk)

        pagamento = Pagamento(
            ordem=ordem,
            data_pagamento=request.POST.get('data_pagamento') or timezone.localdate(),
            data_vencimento=request.POST.get('data_vencimento') or None,
            forma_pagamento=forma_pagamento,
            parcelas=parcelas,
            valor=valor,
            status=request.POST.get('status', 'PAGO'),
            nota_fiscal_emitida=request.POST.get('nota_fiscal_emitida') == 'on',
            numero_nota_fiscal=request.POST.get('numero_nota_fiscal', ''),
            data_emissao_nota=request.POST.get('data_emissao_nota') or None,
            data_ultimo_contato=request.POST.get('data_ultimo_contato') or None,
            observacao_cobranca=request.POST.get('observacao_cobranca', ''),
            observacoes=request.POST.get('observacoes', ''),
        )
        if request.FILES.get('comprovante'):
            pagamento.comprovante = request.FILES['comprovante']
        if request.FILES.get('arquivo_nota_fiscal'):
            pagamento.arquivo_nota_fiscal = request.FILES['arquivo_nota_fiscal']
        pagamento.save()
        messages.success(request, f'Pagamento de R$ {pagamento.valor} registrado na OS #{ordem.numero}.')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/pagamento_form.html', {
        'titulo': 'Novo Pagamento',
        'ordens': ordens,
        'ordem_inicial': ordem_inicial,
        'hoje': timezone.localdate(),
        'status_choices': Pagamento.STATUS_CHOICES,
        'forma_choices': Pagamento.FORMA_CHOICES,
        'parcelas_opcoes': range(1, 4),
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_editar(request, pk):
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
        messages.success(request, f'Pagamento da OS #{pagamento.ordem.numero} atualizado com sucesso.')
        return redirect('ordem_detalhe', pk=pagamento.ordem.pk)

    return render(request, 'vendas/pagamento_form.html', {
        'titulo': 'Editar Pagamento',
        'obj': pagamento,
        'ordem_inicial': pagamento.ordem,
        'hoje': timezone.localdate(),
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
        pagamento.delete()
        messages.success(request, f'Pagamento da OS #{numero} excluído com sucesso.')
        return redirect('ordem_detalhe', pk=ordem_pk)
    return render(request, 'vendas/pagamento_confirmar_exclusao.html', {'pagamento': pagamento})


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
def pagamento_lista(request):
    pagamentos = _pagamentos_filtrados(request.GET)
    page = Paginator(pagamentos, 30).get_page(request.GET.get('page'))
    total_filtrado = pagamentos.aggregate(total=Sum('valor'), qtd=Count('id'))
    clientes = Cliente.objects.filter(ordens__pagamentos__isnull=False).distinct().order_by('nome')
    return render(request, 'vendas/pagamento_lista.html', {
        'page': page,
        'clientes': clientes,
        'status_choices': Pagamento.STATUS_CHOICES,
        'forma_choices': Pagamento.FORMA_CHOICES,
        'filtros': request.GET,
        'total_filtrado': total_filtrado,
    })


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_relatorio_pdf(request):
    from .pagamentos_pdf import gerar_relatorio_pagamentos_pdf

    pagamentos = list(_pagamentos_filtrados(request.GET))
    pdf = gerar_relatorio_pagamentos_pdf(pagamentos, request.GET)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="relatorio_pagamentos.pdf"'
    return response


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def pagamento_recibo_pdf(request, pk):
    from .pagamentos_pdf import gerar_recibo_pagamento_pdf

    pagamento = get_object_or_404(Pagamento.objects.select_related('ordem', 'ordem__cliente'), pk=pk)
    pdf = gerar_recibo_pagamento_pdf(pagamento)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="recibo_pagamento_OS_{pagamento.ordem.numero}.pdf"'
    return response


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def relatorio_tornearia(request):
    totais = OrdemServico.objects.exclude(status='CANCELADO').aggregate(
        faturamento=Sum('valor_total'),
        qtd_ordens=Count('id'),
        custo_material=Sum('custo_material'),
        custo_terceiros=Sum('custo_terceiros'),
    )
    recebido = Pagamento.objects.filter(status='PAGO').aggregate(total=Sum('valor'), qtd=Count('id'))
    status_resumo = OrdemServico.objects.values('status').annotate(qtd=Count('id'), total=Sum('valor_total')).order_by('status')
    clientes_ranking = Cliente.objects.annotate(
        qtd_ordens=Count('ordens'),
        total=Sum('ordens__valor_total'),
    ).order_by('-total')[:15]
    servicos_ranking = ServicoPeca.objects.annotate(
        qtd_ordens=Count('ordens'),
        total=Sum('ordens__valor_total'),
    ).order_by('-qtd_ordens')[:15]
    abertas = OrdemServico.objects.exclude(status__in=['ENTREGUE', 'CANCELADO']).select_related('cliente', 'servico')
    return render(request, 'vendas/relatorio_tornearia.html', {
        'totais': totais,
        'recebido': recebido,
        'status_resumo': status_resumo,
        'clientes_ranking': clientes_ranking,
        'servicos_ranking': servicos_ranking,
        'abertas': abertas,
    })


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
            username=username,
            password=password,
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
