from django.contrib import admin
from .models import (
    Comprador, Categoria, Produto, EntradaEstoque,
    Venda, ItemVenda, FormaPagamento,
    Cliente, Veiculo, ServicoPeca, Material, MovimentacaoMaterial,
    OrdemServico, OrdemServicoItem, OrdemServicoMaterial, Pagamento, OrdemFaturamento, RegistroAtividade
)


@admin.register(Comprador)
class CompradorAdmin(admin.ModelAdmin):
    list_display = ['nome', 'cpf', 'telefone', 'cidade', 'ativo', 'data_cadastro']
    list_filter = ['ativo', 'estado']
    search_fields = ['nome', 'cpf', 'telefone']


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ['nome', 'descricao']
    search_fields = ['nome']


class ItemVendaInline(admin.TabularInline):
    model = ItemVenda
    extra = 0
    readonly_fields = ['subtotal']


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = ['codigo', 'nome', 'categoria', 'preco_venda', 'estoque_atual', 'ativo']
    list_filter = ['categoria', 'ativo', 'unidade']
    search_fields = ['nome', 'codigo']


@admin.register(EntradaEstoque)
class EntradaEstoqueAdmin(admin.ModelAdmin):
    list_display = ['produto', 'quantidade', 'preco_custo', 'fornecedor', 'data_entrada', 'usuario']
    list_filter = ['data_entrada']
    search_fields = ['produto__nome', 'fornecedor', 'nota_fiscal']
    readonly_fields = ['data_entrada']


@admin.register(FormaPagamento)
class FormaPagamentoAdmin(admin.ModelAdmin):
    list_display = ['nome', 'ativo']


@admin.register(Venda)
class VendaAdmin(admin.ModelAdmin):
    list_display = ['numero', 'comprador', 'total', 'status', 'forma_pagamento', 'data_venda']
    list_filter = ['status', 'forma_pagamento', 'data_venda']
    search_fields = ['numero', 'comprador__nome']
    readonly_fields = ['numero', 'data_venda', 'subtotal', 'total']
    inlines = [ItemVendaInline]


@admin.register(ItemVenda)
class ItemVendaAdmin(admin.ModelAdmin):
    list_display = ['venda', 'produto', 'quantidade', 'preco_unitario', 'subtotal']


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ['nome', 'documento', 'responsavel', 'telefone', 'cidade', 'ativo', 'data_cadastro']
    list_filter = ['ativo', 'cidade']
    search_fields = ['nome', 'documento', 'responsavel', 'telefone', 'email']


@admin.register(Veiculo)
class VeiculoAdmin(admin.ModelAdmin):
    list_display = ['placa', 'cliente', 'marca', 'modelo', 'ano', 'quilometragem', 'ativo']
    list_filter = ['ativo', 'marca', 'ano']
    search_fields = ['placa', 'cliente__nome', 'marca', 'modelo', 'chassi']


@admin.register(ServicoPeca)
class ServicoPecaAdmin(admin.ModelAdmin):
    list_display = ['codigo', 'nome', 'categoria', 'valor_base', 'tempo_estimado_horas', 'ativo']
    list_filter = ['ativo', 'categoria']
    search_fields = ['codigo', 'nome', 'descricao']


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ['codigo', 'nome', 'unidade', 'estoque_atual', 'estoque_minimo', 'valor_unitario', 'ativo']
    list_filter = ['ativo', 'unidade']
    search_fields = ['codigo', 'nome', 'descricao']


@admin.register(MovimentacaoMaterial)
class MovimentacaoMaterialAdmin(admin.ModelAdmin):
    list_display = ['material', 'tipo', 'quantidade', 'valor_unitario', 'estoque_anterior', 'estoque_posterior', 'ordem', 'usuario', 'data']
    list_filter = ['tipo', 'data']
    search_fields = ['material__nome', 'material__codigo', 'ordem__numero', 'observacao']
    readonly_fields = ['data']


class PagamentoInline(admin.TabularInline):
    model = Pagamento
    extra = 0


class OrdemFaturamentoInline(admin.TabularInline):
    model = OrdemFaturamento
    extra = 0
    readonly_fields = ['numero', 'data_geracao', 'atualizado_em']


class RegistroAtividadeInline(admin.TabularInline):
    model = RegistroAtividade
    extra = 0
    readonly_fields = ['usuario', 'acao', 'descricao', 'criado_em']
    can_delete = False


class OrdemServicoItemInline(admin.TabularInline):
    model = OrdemServicoItem
    extra = 0


class OrdemServicoMaterialInline(admin.TabularInline):
    model = OrdemServicoMaterial
    extra = 0


@admin.register(OrdemServico)
class OrdemServicoAdmin(admin.ModelAdmin):
    list_display = ['numero', 'cliente', 'veiculo', 'titulo', 'status', 'prioridade', 'prazo_entrega', 'materiais_baixados', 'producao_inicio', 'producao_fim', 'valor_total']
    list_filter = ['status', 'prioridade', 'prazo_entrega', 'materiais_baixados', 'checklist_pronto_entrega', 'checklist_freios', 'checklist_luzes']
    search_fields = ['numero', 'cliente__nome', 'veiculo__placa', 'veiculo__modelo', 'titulo', 'servico__nome']
    readonly_fields = ['valor_total', 'data_abertura']
    inlines = [OrdemServicoItemInline, OrdemServicoMaterialInline, OrdemFaturamentoInline, PagamentoInline, RegistroAtividadeInline]


@admin.register(OrdemServicoItem)
class OrdemServicoItemAdmin(admin.ModelAdmin):
    list_display = ['ordem', 'servico', 'quantidade', 'valor_unitario']
    search_fields = ['ordem__numero', 'servico__nome', 'descricao']


@admin.register(OrdemServicoMaterial)
class OrdemServicoMaterialAdmin(admin.ModelAdmin):
    list_display = ['ordem', 'material', 'quantidade', 'valor_unitario']
    search_fields = ['ordem__numero', 'material__nome', 'descricao']


@admin.register(Pagamento)
class PagamentoAdmin(admin.ModelAdmin):
    list_display = ['ordem', 'data_pagamento', 'data_vencimento', 'forma_pagamento', 'parcelas', 'valor', 'status', 'nota_fiscal_emitida']
    list_filter = ['status', 'forma_pagamento', 'data_pagamento', 'data_vencimento', 'nota_fiscal_emitida']
    search_fields = ['ordem__numero', 'ordem__cliente__nome']


@admin.register(OrdemFaturamento)
class OrdemFaturamentoAdmin(admin.ModelAdmin):
    list_display = ['numero', 'ordem', 'status', 'valor', 'forma_pagamento', 'parcelas', 'numero_nota_fiscal', 'data_geracao']
    list_filter = ['status', 'forma_pagamento', 'data_geracao', 'data_emissao_nota']
    search_fields = ['numero', 'ordem__numero', 'ordem__cliente__nome', 'numero_nota_fiscal']
    readonly_fields = ['numero', 'data_geracao', 'atualizado_em']


@admin.register(RegistroAtividade)
class RegistroAtividadeAdmin(admin.ModelAdmin):
    list_display = ['ordem', 'acao', 'usuario', 'criado_em']
    list_filter = ['acao', 'criado_em']
    search_fields = ['ordem__numero', 'ordem__cliente__nome', 'usuario__username', 'descricao']
    readonly_fields = ['ordem', 'pagamento', 'usuario', 'acao', 'descricao', 'criado_em']
