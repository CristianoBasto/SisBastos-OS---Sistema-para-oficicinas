#!/usr/bin/env python
"""
Zera dados de teste do banco SQLite do projeto.

Uso:
    python scripts/zerar_dados_teste.py
    python scripts/zerar_dados_teste.py --confirmar-zerar
    python scripts/zerar_dados_teste.py --confirmar-zerar --incluir-sistema-antigo

Por segurança, sem --confirmar-zerar o script apenas mostra o que seria apagado.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")


def setup_django():
    import django

    django.setup()


def modelos_para_limpar(incluir_sistema_antigo: bool):
    from vendas.models import (
        Categoria,
        Cliente,
        Comprador,
        EntradaEstoque,
        FormaPagamento,
        ItemVenda,
        Material,
        MovimentacaoMaterial,
        OrdemServico,
        OrdemServicoItem,
        OrdemServicoMaterial,
        Pagamento,
        Produto,
        ServicoPeca,
        Venda,
    )

    modelos = [
        ("Pagamentos", Pagamento),
        ("Movimentações de materiais", MovimentacaoMaterial),
        ("Materiais das OS", OrdemServicoMaterial),
        ("Serviços das OS", OrdemServicoItem),
        ("Ordens de serviço", OrdemServico),
        ("Serviços/Peças", ServicoPeca),
        ("Materiais", Material),
        ("Clientes/Fornecedores", Cliente),
        ("Entradas/compras de estoque antigas", EntradaEstoque),
        ("Compradores/fornecedores antigos", Comprador),
    ]

    if incluir_sistema_antigo:
        modelos.extend(
            [
                ("Itens de venda antiga", ItemVenda),
                ("Vendas antigas", Venda),
                ("Produtos antigos", Produto),
                ("Categorias antigas", Categoria),
                ("Formas de pagamento antigas", FormaPagamento),
            ]
        )

    return modelos


def resetar_sequencias(modelos):
    from django.db import connection

    tabelas = [modelo._meta.db_table for _, modelo in modelos]
    with connection.cursor() as cursor:
        for tabela in tabelas:
            try:
                cursor.execute("DELETE FROM sqlite_sequence WHERE name = %s", [tabela])
            except Exception:
                pass


def main():
    parser = argparse.ArgumentParser(description="Zera dados de teste do SQLite.")
    parser.add_argument(
        "--confirmar-zerar",
        action="store_true",
        help="Executa a limpeza. Sem esta opção, roda apenas em modo simulação.",
    )
    parser.add_argument(
        "--incluir-sistema-antigo",
        action="store_true",
        help="Também apaga produtos, categorias, formas de pagamento e vendas do sistema antigo.",
    )
    args = parser.parse_args()

    setup_django()
    modelos = modelos_para_limpar(args.incluir_sistema_antigo)

    print("Banco:", BASE_DIR / "db.sqlite3")
    print("Modo:", "EXECUTAR LIMPEZA" if args.confirmar_zerar else "SIMULAÇÃO")
    print("Usuários, grupos e permissões: serão mantidos")
    print()

    total = 0
    for nome, modelo in modelos:
        qtd = modelo.objects.count()
        total += qtd
        print(f"{nome}: {qtd}")

    print()
    print(f"Total de registros selecionados: {total}")

    if not args.confirmar_zerar:
        print()
        print("Nada foi apagado. Para zerar de verdade, rode com --confirmar-zerar.")
        return

    for nome, modelo in modelos:
        apagados, _ = modelo.objects.all().delete()
        print(f"Apagado: {nome} ({apagados})")

    resetar_sequencias(modelos)
    print()
    print("Dados zerados com sucesso.")


if __name__ == "__main__":
    main()
