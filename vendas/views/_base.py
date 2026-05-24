# vendas/views/_base.py
# Constantes, helpers e imports compartilhados por todos os módulos de views.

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

from ..models import (
    Comprador, Produto, Categoria, EntradaEstoque,
    Venda, ItemVenda, FormaPagamento,
    Cliente, Veiculo, ServicoPeca, Material, MovimentacaoMaterial,
    OrdemServico, OrdemServicoItem, OrdemServicoMaterial, Pagamento, OrdemFaturamento, RegistroAtividade
)

# ─── Constantes ──────────────────────────────────────────────────────────────

PERFIL_GERENTE = 'Gerente'
PERFIL_FINANCEIRO = 'Financeiro'
PERFIL_PRODUCAO = 'Mecânico'
STATUS_FATURAMENTO_OS = ['APROVADO', 'AGUARDANDO_MATERIAL', 'PRODUCAO', 'FINALIZADO', 'ENTREGUE']
ESTADOS_BR = ['AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS','MG','PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC','SP','SE','TO']

# ─── Helpers de autenticação ─────────────────────────────────────────────────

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

# ─── Helpers numéricos ───────────────────────────────────────────────────────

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


def _csv_response(nome_arquivo, cabecalho, linhas):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{nome_arquivo}"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(cabecalho)
    for linha in linhas:
        writer.writerow(linha)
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
