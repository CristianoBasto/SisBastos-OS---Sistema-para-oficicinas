from django.urls import path
from . import views

urlpatterns = [
    # Auth
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),

    # Dashboard
    path('', views.dashboard, name='dashboard'),

    # SisBastos OS
    path('clientes/', views.cliente_lista, name='cliente_lista'),
    path('clientes/novo/', views.cliente_novo, name='cliente_novo'),
    path('clientes/<int:pk>/editar/', views.cliente_editar, name='cliente_editar'),
    path('clientes/<int:pk>/', views.cliente_detalhe, name='cliente_detalhe'),
    path('api/cnpj/<str:cnpj>/', views.api_cnpj, name='api_cnpj'),

    path('veiculos/', views.veiculo_lista, name='veiculo_lista'),
    path('veiculos/novo/', views.veiculo_novo, name='veiculo_novo'),
    path('veiculos/<int:pk>/editar/', views.veiculo_editar, name='veiculo_editar'),
    path('veiculos/<int:pk>/', views.veiculo_detalhe, name='veiculo_detalhe'),

    path('servicos/', views.servico_lista, name='servico_lista'),
    path('servicos/novo/', views.servico_novo, name='servico_novo'),
    path('servicos/<int:pk>/editar/', views.servico_editar, name='servico_editar'),
    path('cadastros/indicadores/', views.indicadores_cadastros, name='indicadores_cadastros'),
    path('materiais/', views.material_lista, name='material_lista'),
    path('materiais/novo/', views.material_novo, name='material_novo'),
    path('materiais/<int:pk>/editar/', views.material_editar, name='material_editar'),
    path('materiais/<int:pk>/entrada/', views.material_entrada, name='material_entrada'),
    path('materiais/<int:pk>/ajuste/', views.material_ajuste, name='material_ajuste'),
    path('materiais/movimentacoes/', views.material_movimentacoes, name='material_movimentacoes'),
    path('materiais/estoque-baixo/', views.material_estoque_baixo, name='material_estoque_baixo'),
    path('materiais/relatorio/', views.relatorio_estoque, name='relatorio_estoque'),
    path('materiais/relatorio/pdf/', views.relatorio_estoque_pdf, name='relatorio_estoque_pdf'),

    path('ordens/', views.ordem_lista, name='ordem_lista'),
    path('ordens/producao/', views.producao_kanban, name='producao_kanban'),
    path('ordens/producao/relatorio/', views.producao_relatorio, name='producao_relatorio'),
    path('ordens/nova/', views.ordem_nova, name='ordem_nova'),
    path('ordens/<int:pk>/status/', views.ordem_alterar_status, name='ordem_alterar_status'),
    path('ordens/<int:pk>/editar/', views.ordem_editar, name='ordem_editar'),
    path('ordens/<int:pk>/orcamento/pdf/', views.ordem_orcamento_pdf, name='ordem_orcamento_pdf'),
    path('ordens/<int:pk>/orcamento/whatsapp/', views.ordem_orcamento_whatsapp, name='ordem_orcamento_whatsapp'),
    path('ordens/<int:pk>/ficha-producao/pdf/', views.ordem_ficha_producao_pdf, name='ordem_ficha_producao_pdf'),
    path('ordens/<int:pk>/entregar/', views.ordem_entregar, name='ordem_entregar'),
    path('ordens/<int:pk>/entrega/pdf/', views.ordem_entrega_pdf, name='ordem_entrega_pdf'),
    path('ordens/<int:pk>/', views.ordem_detalhe, name='ordem_detalhe'),

    path('pagamentos/', views.pagamento_lista, name='pagamento_lista'),
    path('pagamentos/receber/', views.financeiro_receber, name='financeiro_receber'),
    path('pagamentos/novo/', views.pagamento_novo, name='pagamento_novo'),
    path('pagamentos/relatorio/pdf/', views.pagamento_relatorio_pdf, name='pagamento_relatorio_pdf'),
    path('pagamentos/<int:pk>/recibo/pdf/', views.pagamento_recibo_pdf, name='pagamento_recibo_pdf'),
    path('pagamentos/<int:pk>/editar/', views.pagamento_editar, name='pagamento_editar'),
    path('pagamentos/<int:pk>/excluir/', views.pagamento_excluir, name='pagamento_excluir'),
    path('ordens/<int:ordem_pk>/pagamento/', views.pagamento_novo, name='pagamento_ordem_novo'),
    path('faturamento/', views.faturamento_lista, name='faturamento_lista'),
    path('faturamento/<int:pk>/editar/', views.faturamento_editar, name='faturamento_editar'),
    path('faturamento/<int:pk>/pdf/', views.faturamento_pdf, name='faturamento_pdf'),
    path('faturamento/<int:faturamento_pk>/pagamento/', views.pagamento_novo, name='pagamento_faturamento_novo'),
    path('ordens/<int:ordem_pk>/faturamento/gerar/', views.faturamento_gerar, name='faturamento_gerar'),

    path('relatorios/financeiro/', views.relatorio_tornearia, name='relatorio_tornearia'),
    path('backup/', views.backup_sistema, name='backup_sistema'),
    path('backup/banco/', views.backup_banco, name='backup_banco'),
    path('exportar/clientes.csv', views.exportar_clientes_csv, name='exportar_clientes_csv'),
    path('exportar/ordens.csv', views.exportar_ordens_csv, name='exportar_ordens_csv'),
    path('exportar/pagamentos.csv', views.exportar_pagamentos_csv, name='exportar_pagamentos_csv'),
    path('exportar/materiais.csv', views.exportar_materiais_csv, name='exportar_materiais_csv'),

    path('usuarios/', views.usuario_lista, name='usuario_lista'),
    path('usuarios/novo/', views.usuario_novo, name='usuario_novo'),
    path('usuarios/<int:pk>/editar/', views.usuario_editar, name='usuario_editar'),

    # Compradores
    path('compradores/', views.comprador_lista, name='comprador_lista'),
    path('compradores/novo/', views.comprador_novo, name='comprador_novo'),
    path('compradores/<int:pk>/editar/', views.comprador_editar, name='comprador_editar'),
    path('compradores/<int:pk>/', views.comprador_detalhe, name='comprador_detalhe'),

    # Produtos
    path('produtos/', views.produto_lista, name='produto_lista'),
    path('produtos/novo/', views.produto_novo, name='produto_novo'),
    path('produtos/<int:pk>/editar/', views.produto_editar, name='produto_editar'),

    # Estoque
    path('estoque/', views.estoque_lista, name='estoque_lista'),
    path('estoque/entrada/', views.estoque_entrada, name='estoque_entrada'),

    # Vendas
    path('vendas/', views.venda_lista, name='venda_lista'),
    path('vendas/nova/', views.venda_nova, name='venda_nova'),
    path('vendas/<int:pk>/', views.venda_detalhe, name='venda_detalhe'),
    path('vendas/<int:pk>/cancelar/', views.venda_cancelar, name='venda_cancelar'),
    path('vendas/<int:pk>/cupom/', views.venda_cupom, name='venda_cupom'),
    path('vendas/<int:pk>/cupom/pdf/', views.venda_cupom_pdf, name='venda_cupom_pdf'),

    # Relatórios
    path('relatorios/', views.relatorio_vendas, name='relatorio_vendas'),

    # API
    path('api/produtos/<int:pk>/', views.api_produto, name='api_produto'),
    path('api/produtos/', views.api_produtos_busca, name='api_produtos_busca'),
]
