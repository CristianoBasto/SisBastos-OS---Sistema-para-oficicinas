# vendas/views/__init__.py
# Re-exporta todas as views — o urls.py não precisa de nenhuma alteração.

from .auth import login_view, logout_view

from .painel import dashboard, indicadores_cadastros, relatorio_tornearia

from .cadastro import (
    # Clientes
    cliente_lista, cliente_novo, cliente_editar, cliente_detalhe,
    api_cnpj,
    # Veículos
    veiculo_lista, veiculo_detalhe, veiculo_novo, veiculo_editar,
    # Serviços
    servico_lista, servico_novo, servico_editar,
    # Materiais
    material_lista, material_novo, material_editar,
    # Usuários
    usuario_lista, usuario_novo, usuario_editar,
    # Backup e exportações
    backup_sistema, backup_banco,
    exportar_clientes_csv, exportar_ordens_csv, exportar_pagamentos_csv, exportar_materiais_csv,
    # Módulo legado (distribuidora)
    comprador_lista, comprador_novo, comprador_editar, comprador_detalhe,
    produto_lista, produto_novo, produto_editar,
    estoque_entrada, estoque_lista,
    venda_lista, venda_nova, venda_detalhe, venda_cancelar, venda_cupom, venda_cupom_pdf,
    api_produto, api_produtos_busca,
    relatorio_vendas,
)

from .estoque import (
    material_entrada, material_ajuste, material_movimentacoes, material_estoque_baixo,
    relatorio_estoque, relatorio_estoque_pdf,
)

from .execucao import (
    ordem_lista, ordem_nova, ordem_editar, ordem_detalhe,
    ordem_alterar_status,
    producao_kanban, producao_relatorio,
    ordem_orcamento_pdf, ordem_orcamento_whatsapp,
    ordem_ficha_producao_pdf,
    ordem_entregar, ordem_entrega_pdf,
)

from .financeiro import (
    faturamento_lista, faturamento_gerar, faturamento_editar, faturamento_pdf,
    pagamento_novo, pagamento_editar, pagamento_excluir, pagamento_lista,
    financeiro_receber,
    pagamento_relatorio_pdf, pagamento_recibo_pdf,
)
