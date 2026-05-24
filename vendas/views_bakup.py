from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.models import User, Group
from django.contrib import messages
from django.db.models import Sum, Count, Q, F
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.utils import timezone
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from functools import wraps
from urllib.parse import quote
from datetime import date, timedelta
import json
import csv
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request

from .models import (
    Comprador, Produto, Categoria, EntradaEstoque,
    Venda, ItemVenda, FormaPagamento,
    Cliente, Veiculo, ServicoPeca, Material, MovimentacaoMaterial,
    OrdemServico, OrdemServicoItem, OrdemServicoMaterial, Pagamento, OrdemFaturamento, RegistroAtividade
)


# ─── Autenticação ────────────────────────────────────────────────────────────

PERFIL_GERENTE = 'Gerente'
PERFIL_FINANCEIRO = 'Financeiro'
PERFIL_PRODUCAO = 'Mecânico'
STATUS_FATURAMENTO_OS = ['APROVADO', 'AGUARDANDO_MATERIAL', 'PRODUCAO', 'FINALIZADO', 'ENTREGUE']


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


def registrar_atividade(ordem, usuario, acao, descricao='', pagamento=None):
    RegistroAtividade.objects.create(
        ordem=ordem,
        pagamento=pagamento,
        usuario=usuario if getattr(usuario, 'is_authenticated', False) else None,
        acao=acao,
        descricao=descricao,
    )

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


# ─── SisBastos OS ───────────────────────────────────────────────────────────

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
                'titulo': 'Editar Cliente',
                'obj': cliente,
                'bloquear_identificacao': bloquear_identificacao,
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
                'titulo': 'Editar Cliente',
                'obj': cliente,
                'bloquear_identificacao': bloquear_identificacao,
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
                'titulo': 'Editar Cliente',
                'obj': cliente,
                'bloquear_identificacao': bloquear_identificacao,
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
        'titulo': 'Editar Cliente',
        'obj': cliente,
        'bloquear_identificacao': bloquear_identificacao,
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
    ordens = cliente.ordens.select_related('veiculo', 'servico').order_by('-data_abertura')
    pagamentos = Pagamento.objects.filter(ordem__cliente=cliente).select_related('ordem')[:20]
    veiculos = cliente.veiculos.order_by('-ativo', 'placa')
    return render(request, 'vendas/cliente_detalhe.html', {
        'cliente': cliente,
        'ordens': ordens,
        'pagamentos': pagamentos,
        'veiculos': veiculos,
    })


@login_required
def veiculo_lista(request):
    q = request.GET.get('q', '')
    veiculos = Veiculo.objects.select_related('cliente')
    if q:
        veiculos = veiculos.filter(
            Q(placa__icontains=q)
            | Q(modelo__icontains=q)
            | Q(marca__icontains=q)
            | Q(cliente__nome__icontains=q)
        )
    page = Paginator(veiculos, 20).get_page(request.GET.get('page'))
    return render(request, 'vendas/veiculo_lista.html', {'page': page, 'q': q})


@login_required
def veiculo_detalhe(request, pk):
    veiculo = get_object_or_404(Veiculo.objects.select_related('cliente'), pk=pk)
    ordens = veiculo.ordens.select_related('cliente', 'servico').order_by('-data_abertura')
    servicos = OrdemServicoItem.objects.filter(ordem__veiculo=veiculo).values(
        'servico__nome'
    ).annotate(qtd=Count('id'), total=Sum('subtotal')).order_by('-qtd')[:10]
    return render(request, 'vendas/veiculo_detalhe.html', {
        'veiculo': veiculo,
        'ordens': ordens,
        'servicos': servicos,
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
    return render(request, 'vendas/veiculo_form.html', {
        'titulo': 'Novo Veículo',
        'clientes': clientes,
    })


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
        'titulo': 'Editar Veículo',
        'obj': veiculo,
        'clientes': clientes,
    })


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
    return render(request, 'vendas/servico_form.html', {'titulo': 'Novo Serviço', 'categoria_choices': ServicoPeca.CATEGORIA_CHOICES})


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
    return render(request, 'vendas/servico_form.html', {'titulo': 'Editar Serviço', 'obj': servico, 'categoria_choices': ServicoPeca.CATEGORIA_CHOICES})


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
    return render(request, 'vendas/material_form.html', {'titulo': 'Novo Material/Peça', 'unidade_choices': Material.UNIDADE_CHOICES})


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
    return render(request, 'vendas/material_form.html', {'titulo': 'Editar Material/Peça', 'obj': material, 'unidade_choices': Material.UNIDADE_CHOICES})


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
                material=material,
                tipo='ENTRADA',
                quantidade=quantidade,
                valor_unitario=material.valor_unitario,
                estoque_anterior=estoque_anterior,
                estoque_posterior=material.estoque_atual,
                observacao=request.POST.get('observacao', ''),
                usuario=request.user,
            )
        messages.success(request, f'Entrada registrada para {material.nome}.')
        return redirect('material_lista')
    return render(request, 'vendas/material_movimento_form.html', {
        'titulo': 'Entrada de Material',
        'material': material,
        'tipo': 'entrada',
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
                material=material,
                tipo='AJUSTE',
                quantidade=diferenca,
                valor_unitario=material.valor_unitario,
                estoque_anterior=estoque_anterior,
                estoque_posterior=material.estoque_atual,
                observacao=request.POST.get('observacao', ''),
                usuario=request.user,
            )
        messages.success(request, f'Estoque de {material.nome} ajustado com sucesso.')
        return redirect('material_lista')
    return render(request, 'vendas/material_movimento_form.html', {
        'titulo': 'Ajuste de Estoque',
        'material': material,
        'tipo': 'ajuste',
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
    if mes_numero == 12:
        fim_mes = date(ano + 1, 1, 1) - timedelta(days=1)
    else:
        fim_mes = date(ano, mes_numero + 1, 1) - timedelta(days=1)

    material_id = params.get('material') or ''
    tipo = params.get('tipo') or ''
    estoque_baixo = params.get('estoque_baixo') == '1'

    movimentacoes = MovimentacaoMaterial.objects.select_related(
        'material', 'ordem', 'usuario'
    ).filter(
        data__date__gte=inicio_mes,
        data__date__lte=fim_mes,
    ).order_by('-data', '-id')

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
    materiais = Material.objects.filter(ativo=True).order_by('nome')
    materiais_estoque = list(Material.objects.filter(ativo=True))
    valor_total_estoque = sum(
        (m.estoque_atual * m.valor_unitario for m in materiais_estoque),
        Decimal('0.00'),
    )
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

    valor_total_movimentado = sum(
        (mov.valor_movimentacao for mov in movimentacoes_lista),
        Decimal('0.00'),
    )
    materiais_movimentados = len({mov.material_id for mov in movimentacoes_lista})

    return {
        'mes_ref': mes_ref,
        'inicio_mes': inicio_mes,
        'fim_mes': fim_mes,
        'material_sel': material_id,
        'tipo_sel': tipo,
        'estoque_baixo_sel': estoque_baixo,
        'materiais': materiais,
        'tipo_choices': MovimentacaoMaterial.TIPO_CHOICES,
        'movimentacoes': movimentacoes_lista,
        'valor_total_estoque': valor_total_estoque,
        'valor_total_movimentado': valor_total_movimentado,
        'materiais_movimentados': materiais_movimentados,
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
    from .estoque_pdf import gerar_relatorio_estoque_pdf

    pdf = gerar_relatorio_estoque_pdf(_relatorio_estoque_context(request.GET))
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="relatorio_estoque.pdf"'
    return response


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


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def producao_kanban(request):
    hoje = timezone.localdate()
    colunas = [
        ('APROVADO', 'Aprovado'),
        ('AGUARDANDO_MATERIAL', 'Aguardando material'),
        ('PRODUCAO', 'Em execução'),
        ('FINALIZADO', 'Finalizado'),
    ]
    colunas_data = []
    for status, label in colunas:
        colunas_data.append({
            'status': status,
            'label': label,
            'ordens': OrdemServico.objects.filter(status=status).select_related('cliente', 'veiculo', 'servico').order_by('prazo_entrega', '-data_abertura'),
        })
    return render(request, 'vendas/producao_kanban.html', {
        'colunas': colunas_data,
        'prioridades_dia': OrdemServico.objects.filter(
            Q(prioridade__in=['URGENTE', 'ALTA']) | Q(prazo_entrega__lte=hoje)
        ).exclude(status__in=['FINALIZADO', 'ENTREGUE', 'CANCELADO']).select_related('cliente', 'veiculo', 'servico').order_by('prazo_entrega', 'prioridade')[:8],
        'status_choices': OrdemServico.STATUS_CHOICES,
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
        segundos = sum((tempo.total_seconds() for tempo in tempos), 0) / len(tempos)
        tempo_medio_horas = segundos / 3600

    ranking_servicos = finalizadas.values('servico__nome').annotate(
        qtd=Count('id'),
        total=Sum('valor_total'),
    ).order_by('-qtd')[:10]

    return render(request, 'vendas/producao_relatorio.html', {
        'inicio': data_inicio,
        'fim': data_fim,
        'finalizadas': finalizadas,
        'em_producao': em_producao,
        'aguardando_material': aguardando_material,
        'atrasadas': atrasadas,
        'tempo_medio_horas': tempo_medio_horas,
        'ranking_servicos': ranking_servicos,
    })


@require_POST
@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_alterar_status(request, pk):
    ordem = get_object_or_404(OrdemServico, pk=pk)
    novo_status = request.POST.get('status')
    status_validos = dict(OrdemServico.STATUS_CHOICES)
    if novo_status not in status_validos:
        messages.error(request, 'Status inválido.')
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
            ordem,
            request.user,
            'STATUS_ALTERADO',
            f'Status alterado de {status_validos.get(status_anterior, status_anterior)} para {status_validos[novo_status]}.',
        )
        messages.success(request, f'OS #{ordem.numero} movida para {status_validos[novo_status]}.')
    return redirect(request.POST.get('next') or 'producao_kanban')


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
        quantidade = item['quantidade']
        if quantidade > material.estoque_atual:
            faltantes.append(f'{material.nome}: solicitado {quantidade}, estoque {material.estoque_atual}')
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
            material.estoque_atual = material.estoque_atual - item.quantidade
            material.save(update_fields=['estoque_atual'])
            MovimentacaoMaterial.objects.create(
                material=material,
                ordem=ordem_bloqueada,
                tipo='BAIXA_OS',
                quantidade=item.quantidade,
                valor_unitario=item.valor_unitario,
                estoque_anterior=estoque_anterior,
                estoque_posterior=material.estoque_atual,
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
        status_ordem = request.POST.get('status', 'ORCAMENTO')
        materiais_post = _materiais_post(request)
        if _status_baixa_material(status_ordem):
            faltantes = _estoque_insuficiente_materiais(materiais_post)
            if faltantes:
                messages.error(request, 'Estoque insuficiente para iniciar/finalizar a OS: ' + '; '.join(faltantes))
                return redirect('ordem_nova')

        ordem = OrdemServico(
            numero=OrdemServico.gerar_numero(),
            cliente_id=cliente_id,
            veiculo_id=veiculo_id,
            servico=servico_padrao,
            titulo=titulo_ordem,
            status=status_ordem,
            prioridade=request.POST.get('prioridade', 'NORMAL'),
            prazo_entrega=request.POST.get('prazo_entrega') or None,
            medidas='',
            observacoes_tecnicas='',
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
        'titulo': 'Nova Ordem de Serviço',
        'clientes': clientes,
        'veiculos': veiculos,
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
    veiculos = Veiculo.objects.filter(ativo=True).select_related('cliente').order_by('placa')
    servicos = ServicoPeca.objects.filter(ativo=True).order_by('nome')
    materiais = Material.objects.filter(ativo=True).order_by('nome')
    if request.method == 'POST':
        status_anterior = ordem.status
        cliente_id = request.POST.get('cliente')
        if not cliente_id:
            messages.error(request, 'Selecione um cliente válido para a ordem de serviço.')
            return redirect('ordem_editar', pk=ordem.pk)
        titulo_ordem = request.POST.get('titulo', '').strip().upper()
        if not titulo_ordem:
            messages.error(request, 'Informe a descrição do serviço principal.')
            return redirect('ordem_editar', pk=ordem.pk)
        veiculo_id = request.POST.get('veiculo') or None
        if veiculo_id and not Veiculo.objects.filter(pk=veiculo_id, cliente_id=cliente_id, ativo=True).exists():
            messages.error(request, 'Selecione um veículo válido para o cliente informado.')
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
        faltantes = _aplicar_fluxo_producao(ordem, status_anterior, request.user)
        if faltantes:
            messages.error(request, 'Estoque insuficiente para baixar materiais: ' + '; '.join(faltantes))
            return redirect('ordem_editar', pk=ordem.pk)
        messages.success(request, 'Ordem de serviço atualizada com sucesso!')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/ordem_form.html', {
        'titulo': 'Editar Ordem de Serviço',
        'obj': ordem,
        'clientes': clientes,
        'veiculos': veiculos,
        'servicos': servicos,
        'materiais': materiais,
        'status_choices': OrdemServico.STATUS_CHOICES,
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
        'ordem': ordem,
        'pagamentos': pagamentos,
        'faturamentos': faturamentos,
        'faturamento_ativo': faturamento_ativo,
        'total_faturado': total_faturado,
        'total_recebido': total_recebido,
        'saldo_receber': saldo_receber,
        'nf_emitidas': nf_emitidas,
        'status_recebimento': status_recebimento,
        'atividades': atividades,
    })


def _salvar_orcamento_pdf(ordem):
    from .orcamento_pdf import gerar_orcamento_pdf

    pdf = gerar_orcamento_pdf(ordem)
    nome_arquivo = f'orcamento_OS_{ordem.numero}.pdf'
    if ordem.orcamento_pdf:
        ordem.orcamento_pdf.delete(save=False)
    ordem.orcamento_pdf.save(nome_arquivo, ContentFile(pdf), save=True)
    return pdf


def _telefone_whatsapp(telefone):
    digitos = re.sub(r'\D', '', telefone or '')
    if len(digitos) in [10, 11]:
        return f'55{digitos}'
    return digitos


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO)
def ordem_orcamento_pdf(request, pk):
    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'servico', 'usuario'),
        pk=pk,
    )
    pdf = _salvar_orcamento_pdf(ordem)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="orcamento_OS_{ordem.numero}.pdf"'
    return response


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO, PERFIL_PRODUCAO)
def ordem_orcamento_whatsapp(request, pk):
    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'servico', 'usuario'),
        pk=pk,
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
    from .producao_pdf import gerar_ficha_producao_pdf

    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'servico', 'usuario'),
        pk=pk,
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
            'valor_total', 'parcelas_orcamento', 'custo_mao_obra',
            'margem_percentual', 'custo_material',
        ])
        registrar_atividade(
            ordem,
            request.user,
            'ENTREGA_REGISTRADA',
            f'Entrega registrada para {ordem.recebido_por or "recebedor não informado"}.',
        )
        messages.success(request, f'Entrega da OS #{ordem.numero} registrada com sucesso.')
        return redirect('ordem_detalhe', pk=ordem.pk)
    return render(request, 'vendas/ordem_entrega_form.html', {'ordem': ordem})


@exigir_perfil(PERFIL_GERENTE, PERFIL_PRODUCAO)
def ordem_entrega_pdf(request, pk):
    from .entrega_pdf import gerar_comprovante_entrega_pdf

    ordem = get_object_or_404(
        OrdemServico.objects.select_related('cliente', 'servico', 'usuario'),
        pk=pk,
    )
    pdf = gerar_comprovante_entrega_pdf(ordem)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="comprovante_entrega_OS_{ordem.numero}.pdf"'
    return response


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
        ordem,
        request.user,
        'FATURAMENTO_GERADO',
        f'Ordem de faturamento #{faturamento.numero} gerada no valor de R$ {faturamento.valor}.',
    )
    messages.success(request, f'Ordem de faturamento #{faturamento.numero} gerada com sucesso.')
    return redirect('faturamento_editar', pk=faturamento.pk)


@exigir_perfil(PERFIL_GERENTE, PERFIL_FINANCEIRO)
def faturamento_editar(request, pk):
    faturamento = get_object_or_404(
        OrdemFaturamento.objects.select_related('ordem', 'ordem__cliente', 'ordem__servico'),
        pk=pk,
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
                faturamento.ordem,
                request.user,
                'NF_INFORMADA',
                f'NF {faturamento.numero_nota_fiscal or "-"} informada na ordem de faturamento #{faturamento.numero}.',
            )
        elif faturamento.status == 'CANCELADA' and status_anterior != 'CANCELADA':
            registrar_atividade(
                faturamento.ordem,
                request.user,
                'FATURAMENTO_CANCELADO',
                f'Ordem de faturamento #{faturamento.numero} cancelada.',
            )
        else:
            registrar_atividade(
                faturamento.ordem,
                request.user,
                'FATURAMENTO_EDITADO',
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
    from .faturamento_pdf import gerar_ordem_faturamento_pdf

    faturamento = get_object_or_404(
        OrdemFaturamento.objects.select_related('ordem', 'ordem__cliente', 'ordem__servico', 'usuario_gerou'),
        pk=pk,
    )
    pdf = gerar_ordem_faturamento_pdf(faturamento)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="ordem_faturamento_{faturamento.numero}.pdf"'
    return response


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

    if faturamento_pk:
        faturamento_origem = get_object_or_404(
            OrdemFaturamento.objects.select_related('ordem', 'ordem__cliente'),
            pk=faturamento_pk,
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
                parcelas=parcelas if gerar_parcelas_boleto else parcelas,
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
                ordem,
                request.user,
                'PAGAMENTO_GERADO',
                f'{parcelas} parcelas de boleto geradas a partir da OF #{faturamento_origem.numero}, total R$ {valor}.',
                pagamentos_criados[0],
            )
            messages.success(request, f'{parcelas} parcelas de boleto registradas na OS #{ordem.numero}.')
        else:
            pagamento = pagamentos_criados[0]
            registrar_atividade(
                ordem,
                request.user,
                'PAGAMENTO_GERADO',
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
    parcelas_vencimentos = [
        timezone.localdate() + timedelta(days=30 * indice)
        for indice in range(3)
    ]
    return render(request, 'vendas/pagamento_form.html', {
        'titulo': titulo,
        'ordens': ordens,
        'ordem_inicial': ordem_inicial,
        'faturamento_origem': faturamento_origem,
        'pagamento_inicial': pagamento_inicial,
        'boleto_parcelado': boleto_parcelado,
        'parcelas_vencimentos': parcelas_vencimentos,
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
        registrar_atividade(
            pagamento.ordem,
            request.user,
            'PAGAMENTO_EDITADO',
            f'Pagamento atualizado para R$ {pagamento.valor}, status {pagamento.get_status_display()} ({pagamento.get_forma_pagamento_display()}).',
            pagamento,
        )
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
        ordem = pagamento.ordem
        descricao = f'Pagamento de R$ {pagamento.valor} excluído.'
        pagamento.delete()
        registrar_atividade(ordem, request.user, 'PAGAMENTO_EXCLUIDO', descricao)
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
        'hoje': hoje,
        'pagamentos': pagamentos,
        'atrasados': atrasados,
        'vencem_hoje': vencem_hoje,
        'proximos': proximos,
        'faturamentos_a_receber': faturamentos_a_receber,
        'total_pendente': pagamentos.aggregate(total=Sum('valor'))['total'] or Decimal('0.00'),
        'total_atrasado': atrasados.aggregate(total=Sum('valor'))['total'] or Decimal('0.00'),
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


def _periodo_mes(params):
    hoje = timezone.localdate()
    mes_ref = params.get('mes') or hoje.strftime('%Y-%m')
    if not re.match(r'^\d{4}-\d{2}$', mes_ref):
        mes_ref = hoje.strftime('%Y-%m')
    ano, mes_numero = [int(parte) for parte in mes_ref.split('-')]
    inicio_mes = date(ano, mes_numero, 1)
    if mes_numero == 12:
        fim_mes = date(ano + 1, 1, 1) - timedelta(days=1)
    else:
        fim_mes = date(ano, mes_numero + 1, 1) - timedelta(days=1)
    return hoje, mes_ref, inicio_mes, fim_mes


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


def _csv_response(nome_arquivo, cabecalho, linhas):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{nome_arquivo}"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(cabecalho)
    for linha in linhas:
        writer.writerow(linha)
    return response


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
            messages.error(request, 'pg_dump não encontrado no servidor. Instale o cliente PostgreSQL para gerar backup.')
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
            '--format', 'plain',
            '--no-owner',
            '--no-privileges',
        ]
        try:
            resultado = subprocess.run(
                comando,
                check=True,
                capture_output=True,
                env=env,
                timeout=120,
            )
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
