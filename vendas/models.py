import re
from django.db import models
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from decimal import Decimal


class Comprador(models.Model):
    """Cadastro de compradores/clientes da distribuidora"""
    nome = models.CharField(max_length=150, verbose_name='Nome Completo')
    cpf = models.CharField(max_length=14, unique=True, verbose_name='CPF')
    telefone = models.CharField(max_length=20, blank=True, verbose_name='Telefone')
    email = models.EmailField(blank=True, verbose_name='E-mail')
    endereco = models.CharField(max_length=250, blank=True, verbose_name='Endereço')
    cidade = models.CharField(max_length=100, blank=True, verbose_name='Cidade')
    estado = models.CharField(max_length=2, blank=True, verbose_name='UF')
    ativo = models.BooleanField(default=True, verbose_name='Ativo')
    data_cadastro = models.DateTimeField(auto_now_add=True, verbose_name='Data de Cadastro')
    observacoes = models.TextField(blank=True, verbose_name='Observações')

    class Meta:
        verbose_name = 'Comprador'
        verbose_name_plural = 'Compradores'
        ordering = ['nome']

    def __str__(self):
        return f'{self.nome} ({self.cpf})'

    @property
    def total_compras(self):
        return self.vendas.filter(status='PAGO').aggregate(
            total=models.Sum('total')
        )['total'] or Decimal('0.00')

    @property
    def quantidade_compras(self):
        return self.vendas.filter(status='PAGO').count()


class Categoria(models.Model):
    """Categorias de bebidas"""
    nome = models.CharField(max_length=80, verbose_name='Categoria')
    descricao = models.TextField(blank=True, verbose_name='Descrição')

    class Meta:
        verbose_name = 'Categoria'
        verbose_name_plural = 'Categorias'
        ordering = ['nome']

    def __str__(self):
        return self.nome


class Produto(models.Model):
    """Cadastro de produtos (bebidas)"""
    UNIDADE_CHOICES = [
        ('UN', 'Unidade'),
        ('CX', 'Caixa'),
        ('PCT', 'Pacote'),
        ('FD', 'Fardo'),
        ('LT', 'Litro'),
    ]

    codigo = models.CharField(max_length=20, unique=True, verbose_name='Código')
    nome = models.CharField(max_length=150, verbose_name='Nome do Produto')
    categoria = models.ForeignKey(
        Categoria, on_delete=models.PROTECT,
        related_name='produtos', verbose_name='Categoria'
    )
    descricao = models.TextField(blank=True, verbose_name='Descrição')
    unidade = models.CharField(max_length=3, choices=UNIDADE_CHOICES, default='UN', verbose_name='Unidade')
    preco_custo = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name='Preço de Custo'
    )
    preco_venda = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name='Preço de Venda'
    )
    estoque_atual = models.DecimalField(
        max_digits=10, decimal_places=3, default=0,
        verbose_name='Estoque Atual'
    )
    estoque_minimo = models.DecimalField(
        max_digits=10, decimal_places=3, default=0,
        verbose_name='Estoque Mínimo'
    )
    ativo = models.BooleanField(default=True, verbose_name='Ativo')
    imagem = models.FileField(upload_to='produtos/', blank=True, null=True, verbose_name='Imagem')
    data_cadastro = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Produto'
        verbose_name_plural = 'Produtos'
        ordering = ['nome']

    def __str__(self):
        return f'{self.codigo} - {self.nome}'

    @property
    def estoque_baixo(self):
        return self.estoque_atual <= self.estoque_minimo

    @property
    def margem_lucro(self):
        if self.preco_custo > 0:
            return ((self.preco_venda - self.preco_custo) / self.preco_custo) * 100
        return 0


class EntradaEstoque(models.Model):
    """Registro de entrada de estoque"""
    produto = models.ForeignKey(
        Produto, on_delete=models.PROTECT,
        related_name='entradas', verbose_name='Produto'
    )
    quantidade = models.DecimalField(
        max_digits=10, decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
        verbose_name='Quantidade'
    )
    preco_custo = models.DecimalField(
        max_digits=10, decimal_places=2,
        verbose_name='Preço de Custo'
    )
    fornecedor = models.CharField(max_length=150, blank=True, verbose_name='Fornecedor')
    nota_fiscal = models.CharField(max_length=50, blank=True, verbose_name='Nota Fiscal')
    data_entrada = models.DateTimeField(auto_now_add=True, verbose_name='Data de Entrada')
    observacoes = models.TextField(blank=True, verbose_name='Observações')
    usuario = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True,
        verbose_name='Usuário Responsável'
    )

    class Meta:
        verbose_name = 'Entrada de Estoque'
        verbose_name_plural = 'Entradas de Estoque'
        ordering = ['-data_entrada']

    def __str__(self):
        return f'Entrada: {self.produto.nome} | Qtd: {self.quantidade} | {self.data_entrada.strftime("%d/%m/%Y")}'

    def save(self, *args, **kwargs):
        # Atualiza o preço de custo do produto e o estoque
        super().save(*args, **kwargs)
        self.produto.preco_custo = self.preco_custo
        self.produto.estoque_atual = models.F('estoque_atual') + self.quantidade
        self.produto.save()
        self.produto.refresh_from_db()


class FormaPagamento(models.Model):
    """Formas de pagamento aceitas"""
    nome = models.CharField(max_length=80, verbose_name='Forma de Pagamento')
    ativo = models.BooleanField(default=True, verbose_name='Ativa')

    class Meta:
        verbose_name = 'Forma de Pagamento'
        verbose_name_plural = 'Formas de Pagamento'
        ordering = ['nome']

    def __str__(self):
        return self.nome


class Venda(models.Model):
    """Registro de vendas"""
    STATUS_CHOICES = [
        ('ABERTO', 'Em Aberto'),
        ('PAGO', 'Pago'),
        ('CANCELADO', 'Cancelado'),
        ('PARCIAL', 'Parcialmente Pago'),
    ]

    numero = models.CharField(max_length=20, unique=True, verbose_name='Número da Venda')
    comprador = models.ForeignKey(
        Comprador, on_delete=models.PROTECT,
        related_name='vendas', verbose_name='Comprador'
    )
    data_venda = models.DateTimeField(auto_now_add=True, verbose_name='Data da Venda')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='ABERTO', verbose_name='Status')
    forma_pagamento = models.ForeignKey(
        FormaPagamento, on_delete=models.PROTECT,
        verbose_name='Forma de Pagamento'
    )
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Subtotal')
    desconto = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Desconto')
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total')
    observacoes = models.TextField(blank=True, verbose_name='Observações')
    usuario = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True,
        verbose_name='Vendedor'
    )
    cupom_emitido = models.BooleanField(default=False, verbose_name='Cupom Emitido')

    class Meta:
        verbose_name = 'Venda'
        verbose_name_plural = 'Vendas'
        ordering = ['-data_venda']

    def __str__(self):
        return f'Venda #{self.numero} - {self.comprador.nome}'

    def calcular_totais(self):
        subtotal = sum(item.subtotal for item in self.itens.all())
        self.subtotal = subtotal
        self.total = subtotal - self.desconto
        self.save()

    @classmethod
    def gerar_numero(cls):
        import datetime
        hoje = datetime.date.today()
        prefixo = hoje.strftime('%Y%m%d')
        ultima = cls.objects.filter(numero__startswith=prefixo).order_by('-numero').first()
        if ultima:
            seq = int(ultima.numero[-4:]) + 1
        else:
            seq = 1
        return f'{prefixo}{seq:04d}'


class ItemVenda(models.Model):
    """Itens de uma venda"""
    venda = models.ForeignKey(
        Venda, on_delete=models.CASCADE,
        related_name='itens', verbose_name='Venda'
    )
    produto = models.ForeignKey(
        Produto, on_delete=models.PROTECT,
        related_name='itens_venda', verbose_name='Produto'
    )
    quantidade = models.DecimalField(
        max_digits=10, decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
        verbose_name='Quantidade'
    )
    preco_unitario = models.DecimalField(max_digits=10, decimal_places=2, verbose_name='Preço Unitário')
    desconto_item = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name='Desconto no Item')
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Subtotal')

    class Meta:
        verbose_name = 'Item da Venda'
        verbose_name_plural = 'Itens da Venda'

    def __str__(self):
        return f'{self.produto.nome} x {self.quantidade}'

    def save(self, *args, **kwargs):
        self.subtotal = (self.quantidade * self.preco_unitario) - self.desconto_item
        super().save(*args, **kwargs)


class Cliente(models.Model):
    """Cadastro de clientes."""
    codigo = models.PositiveIntegerField(unique=True, null=True, blank=True, verbose_name='Código')
    nome = models.CharField(max_length=150, verbose_name='Nome/Razão Social')
    documento = models.CharField(max_length=20, blank=True, verbose_name='CPF/CNPJ')
    responsavel = models.CharField(max_length=150, blank=True, verbose_name='Responsável')
    telefone = models.CharField(max_length=20, blank=True, verbose_name='Telefone')
    email = models.EmailField(blank=True, verbose_name='E-mail')
    endereco = models.CharField(max_length=250, blank=True, verbose_name='Endereço')
    cidade = models.CharField(max_length=100, blank=True, verbose_name='Cidade')
    observacoes = models.TextField(blank=True, verbose_name='Observações')
    ativo = models.BooleanField(default=True, verbose_name='Ativo')
    data_cadastro = models.DateTimeField(auto_now_add=True, verbose_name='Data de Cadastro')

    class Meta:
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'
        ordering = ['nome']

    def __str__(self):
        return f'{self.codigo} - {self.nome}' if self.codigo else self.nome

    @staticmethod
    def limpar_documento(documento):
        return re.sub(r'\D', '', documento or '')

    @staticmethod
    def cpf_valido(cpf):
        cpf = Cliente.limpar_documento(cpf)
        if len(cpf) != 11 or cpf == cpf[0] * 11:
            return False
        soma = sum(int(cpf[i]) * (10 - i) for i in range(9))
        digito = (soma * 10) % 11
        if digito == 10:
            digito = 0
        if digito != int(cpf[9]):
            return False
        soma = sum(int(cpf[i]) * (11 - i) for i in range(10))
        digito = (soma * 10) % 11
        if digito == 10:
            digito = 0
        return digito == int(cpf[10])

    @staticmethod
    def cnpj_valido(cnpj):
        cnpj = Cliente.limpar_documento(cnpj)
        if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
            return False
        pesos_primeiro = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        pesos_segundo = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        soma = sum(int(cnpj[i]) * pesos_primeiro[i] for i in range(12))
        resto = soma % 11
        digito = 0 if resto < 2 else 11 - resto
        if digito != int(cnpj[12]):
            return False
        soma = sum(int(cnpj[i]) * pesos_segundo[i] for i in range(13))
        resto = soma % 11
        digito = 0 if resto < 2 else 11 - resto
        return digito == int(cnpj[13])

    @classmethod
    def validar_documento(cls, documento):
        documento_limpo = cls.limpar_documento(documento)
        if not documento_limpo:
            return ''
        if len(documento_limpo) == 11:
            return '' if cls.cpf_valido(documento_limpo) else 'CPF inválido.'
        if len(documento_limpo) == 14:
            return '' if cls.cnpj_valido(documento_limpo) else 'CNPJ inválido.'
        return 'Informe um CPF com 11 dígitos ou CNPJ com 14 dígitos.'

    def _documento_duplicado(self):
        documento_limpo = self.limpar_documento(self.documento)
        if not documento_limpo:
            return None
        clientes = self.__class__.objects.exclude(documento='').only('id', 'codigo', 'nome', 'documento')
        if self.pk:
            clientes = clientes.exclude(pk=self.pk)
        for cliente in clientes:
            if self.limpar_documento(cliente.documento) == documento_limpo:
                return cliente
        return None

    def tem_vinculo_operacional(self):
        if not self.pk:
            return False
        return self.ordens.exists() or self.ordens.filter(pagamentos__isnull=False).exists()

    def identificacao_alterada(self):
        if not self.pk:
            return False
        try:
            original = self.__class__.objects.only('nome', 'documento').get(pk=self.pk)
        except self.__class__.DoesNotExist:
            return False
        nome_alterado = (original.nome or '').strip() != (self.nome or '').strip()
        documento_alterado = self.limpar_documento(original.documento) != self.limpar_documento(self.documento)
        return nome_alterado or documento_alterado

    def clean(self):
        super().clean()
        if self.tem_vinculo_operacional() and self.identificacao_alterada():
            raise ValidationError(
                'Cliente com ordem de serviço ou pagamento vinculado não permite alteração de nome ou CPF/CNPJ.'
            )
        erro_documento = self.validar_documento(self.documento)
        if erro_documento:
            raise ValidationError({'documento': erro_documento})
        cliente = self._documento_duplicado()
        if cliente:
            raise ValidationError({
                'documento': f'Este CPF/CNPJ já está cadastrado para o cliente #{cliente.codigo} - {cliente.nome}.'
            })

    @classmethod
    def gerar_codigo(cls):
        maior = cls.objects.aggregate(maior=models.Max('codigo'))['maior'] or 99
        return maior + 1

    def save(self, *args, **kwargs):
        self.documento = self.limpar_documento(self.documento)
        self.clean()
        if not self.codigo:
            self.codigo = self.gerar_codigo()
        super().save(*args, **kwargs)

    @property
    def total_faturado(self):
        return self.ordens.filter(status__in=[
            'APROVADO', 'AGUARDANDO_MATERIAL', 'PRODUCAO', 'FINALIZADO', 'ENTREGUE'
        ]).aggregate(
            total=models.Sum('valor_total')
        )['total'] or Decimal('0.00')

    @property
    def total_pago(self):
        return Pagamento.objects.filter(
            ordem__cliente=self, status='PAGO'
        ).aggregate(total=models.Sum('valor'))['total'] or Decimal('0.00')


class Veiculo(models.Model):
    """Veículos vinculados aos clientes para ordens de serviço automotivas."""
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT,
        related_name='veiculos', verbose_name='Cliente'
    )
    placa = models.CharField(max_length=10, unique=True, verbose_name='Placa')
    marca = models.CharField(max_length=80, blank=True, verbose_name='Marca')
    modelo = models.CharField(max_length=120, verbose_name='Modelo')
    ano = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name='Ano')
    cor = models.CharField(max_length=50, blank=True, verbose_name='Cor')
    chassi = models.CharField(max_length=40, blank=True, verbose_name='Chassi')
    quilometragem = models.PositiveIntegerField(null=True, blank=True, verbose_name='Quilometragem')
    observacoes = models.TextField(blank=True, verbose_name='Observações')
    ativo = models.BooleanField(default=True, verbose_name='Ativo')
    criado_em = models.DateTimeField(auto_now_add=True, verbose_name='Cadastro')

    class Meta:
        verbose_name = 'Veículo'
        verbose_name_plural = 'Veículos'
        ordering = ['placa']

    def __str__(self):
        dados = f'{self.placa} - {self.modelo}'
        return f'{dados} ({self.cliente.nome})' if self.cliente_id else dados

    @property
    def total_faturado(self):
        return self.ordens.filter(status__in=[
            'APROVADO', 'AGUARDANDO_MATERIAL', 'PRODUCAO', 'FINALIZADO', 'ENTREGUE'
        ]).aggregate(total=models.Sum('valor_total'))['total'] or Decimal('0.00')

    @property
    def total_ordens(self):
        return self.ordens.exclude(status='CANCELADO').count()

    @property
    def ultima_ordem(self):
        return self.ordens.order_by('-data_abertura').first()

    def save(self, *args, **kwargs):
        self.placa = (self.placa or '').strip().upper()
        self.chassi = (self.chassi or '').strip().upper()
        super().save(*args, **kwargs)


class ServicoPeca(models.Model):
    """Serviços ou peças oferecidos."""
    CATEGORIA_CHOICES = [
        ('REVISAO', 'Revisão'),
        ('SUSPENSAO', 'Suspensão'),
        ('FREIO', 'Freio'),
        ('MOTOR', 'Motor'),
        ('ELETRICA', 'Elétrica'),
        ('ALINHAMENTO', 'Alinhamento/Balanceamento'),
        ('FUNILARIA', 'Funilaria/Pintura'),
        ('DIAGNOSTICO', 'Diagnóstico'),
        ('OUTROS', 'Outros'),
    ]

    codigo = models.CharField(max_length=30, unique=True, blank=True, verbose_name='Código')
    nome = models.CharField(max_length=150, verbose_name='Serviço')
    categoria = models.CharField(max_length=20, choices=CATEGORIA_CHOICES, default='OUTROS', verbose_name='Categoria')
    descricao = models.TextField(blank=True, verbose_name='Descrição')
    valor_base = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor Base')
    tempo_estimado_horas = models.DecimalField(
        max_digits=8, decimal_places=2, default=0,
        verbose_name='Tempo Estimado (h)'
    )
    ativo = models.BooleanField(default=True, verbose_name='Ativo')

    class Meta:
        verbose_name = 'Serviço'
        verbose_name_plural = 'Serviços'
        ordering = ['nome']

    def __str__(self):
        return f'{self.codigo} - {self.nome}'

    @classmethod
    def gerar_codigo(cls):
        codigos = cls.objects.filter(codigo__regex=r'^\d+$').values_list('codigo', flat=True)
        maior = 2399
        for codigo in codigos:
            maior = max(maior, int(codigo))
        return str(maior + 1)

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = self.gerar_codigo()
        super().save(*args, **kwargs)


class Material(models.Model):
    """Materiais e peças usados nos orçamentos e ordens de serviço."""
    UNIDADE_CHOICES = [
        ('UN', 'Unidade'),
        ('PC', 'Peça'),
        ('JG', 'Jogo'),
        ('KG', 'Quilograma'),
        ('G', 'Grama'),
        ('M', 'Metro'),
        ('CM', 'Centímetro'),
        ('MM', 'Milímetro'),
        ('M2', 'Metro quadrado'),
        ('M3', 'Metro cúbico'),
        ('LT', 'Litro'),
        ('ML', 'Mililitro'),
        ('SC', 'Saco'),
        ('BARRA', 'Barra'),
        ('CHAPA', 'Chapa'),
        ('TUBO', 'Tubo'),
    ]

    codigo = models.CharField(max_length=30, unique=True, blank=True, verbose_name='Código')
    nome = models.CharField(max_length=150, verbose_name='Material/Peça')
    descricao = models.TextField(blank=True, verbose_name='Descrição')
    unidade = models.CharField(max_length=20, choices=UNIDADE_CHOICES, default='UN', verbose_name='Unidade')
    estoque_atual = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Estoque Atual')
    estoque_minimo = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Estoque Mínimo')
    valor_unitario = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor Unitário')
    ativo = models.BooleanField(default=True, verbose_name='Ativo')

    class Meta:
        verbose_name = 'Material/Peça'
        verbose_name_plural = 'Materiais/Peças'
        ordering = ['nome']

    def __str__(self):
        return f'{self.codigo} - {self.nome}' if self.codigo else self.nome

    @classmethod
    def gerar_codigo(cls):
        codigos = cls.objects.filter(codigo__regex=r'^\d+$').values_list('codigo', flat=True)
        maior = 0
        for codigo in codigos:
            maior = max(maior, int(codigo))
        return str(maior + 1)

    def save(self, *args, **kwargs):
        if not self.codigo:
            self.codigo = self.gerar_codigo()
        super().save(*args, **kwargs)

    @property
    def estoque_baixo(self):
        return self.estoque_minimo > 0 and self.estoque_atual <= self.estoque_minimo


class MovimentacaoMaterial(models.Model):
    """Histórico de entradas, baixas e ajustes de materiais/peças."""
    TIPO_CHOICES = [
        ('ENTRADA', 'Entrada'),
        ('BAIXA_OS', 'Baixa por OS'),
        ('AJUSTE', 'Ajuste'),
    ]

    material = models.ForeignKey(
        Material, on_delete=models.PROTECT,
        related_name='movimentacoes', verbose_name='Material/Peça'
    )
    ordem = models.ForeignKey(
        'OrdemServico', on_delete=models.SET_NULL,
        related_name='movimentacoes_materiais', null=True, blank=True,
        verbose_name='Ordem de Serviço'
    )
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, verbose_name='Tipo')
    quantidade = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Quantidade')
    valor_unitario = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor Unitário')
    estoque_anterior = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Estoque Anterior')
    estoque_posterior = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Estoque Posterior')
    observacao = models.TextField(blank=True, verbose_name='Observação')
    usuario = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Usuário'
    )
    data = models.DateTimeField(auto_now_add=True, verbose_name='Data')

    class Meta:
        verbose_name = 'Movimentação de Material/Peça'
        verbose_name_plural = 'Movimentações de Materiais/Peças'
        ordering = ['-data']

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.material.nome} ({self.quantidade})'

    @property
    def valor_movimentacao(self):
        valor = self.valor_unitario or self.material.valor_unitario
        return abs(self.quantidade) * valor


class OrdemServico(models.Model):
    STATUS_CHOICES = [
        ('ORCAMENTO', 'Aguardando Aprovação'),
        ('APROVADO', 'Aprovado'),
        ('PRODUCAO', 'Em execução'),
        ('AGUARDANDO_MATERIAL', 'Aguardando peça'),
        ('FINALIZADO', 'Finalizado'),
        ('ENTREGUE', 'Entregue'),
        ('CANCELADO', 'Cancelado'),
    ]
    PRIORIDADE_CHOICES = [
        ('BAIXA', 'Baixa'),
        ('NORMAL', 'Normal'),
        ('ALTA', 'Alta'),
        ('URGENTE', 'Urgente'),
    ]
    FORMA_ORCAMENTO_CHOICES = [
        ('A_VISTA', 'Pagamento à vista'),
        ('PIX', 'PIX'),
        ('DINHEIRO', 'Dinheiro'),
        ('CARTAO', 'Cartão'),
        ('BOLETO', 'Boleto'),
    ]

    numero = models.CharField(max_length=20, unique=True, verbose_name='Número da OS')
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT,
        related_name='ordens', verbose_name='Cliente'
    )
    veiculo = models.ForeignKey(
        Veiculo, on_delete=models.PROTECT,
        related_name='ordens', null=True, blank=True, verbose_name='Veículo'
    )
    servico = models.ForeignKey(
        ServicoPeca, on_delete=models.PROTECT,
        related_name='ordens', verbose_name='Serviço'
    )
    titulo = models.CharField(max_length=180, verbose_name='Título')
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default='ORCAMENTO', verbose_name='Status')
    prioridade = models.CharField(max_length=10, choices=PRIORIDADE_CHOICES, default='NORMAL', verbose_name='Prioridade')
    data_abertura = models.DateTimeField(auto_now_add=True, verbose_name='Abertura')
    prazo_entrega = models.DateField(null=True, blank=True, verbose_name='Prazo')
    medidas = models.TextField(blank=True, verbose_name='Medidas')
    desenho_referencia = models.FileField(upload_to='ordens/desenhos/', blank=True, null=True, verbose_name='Desenho/Referência')
    orcamento_pdf = models.FileField(upload_to='ordens/orcamentos/', blank=True, null=True, verbose_name='Orçamento PDF')
    foto_peca = models.FileField(upload_to='ordens/fotos/', blank=True, null=True, verbose_name='Foto da Peça')
    observacoes_tecnicas = models.TextField(blank=True, verbose_name='Observações Técnicas')
    diagnostico = models.TextField(blank=True, verbose_name='Diagnóstico')
    km_entrada = models.PositiveIntegerField(null=True, blank=True, verbose_name='Km de Entrada')
    checklist_oleo = models.BooleanField(default=False, verbose_name='Óleo Conferido')
    checklist_pneus = models.BooleanField(default=False, verbose_name='Pneus Conferidos')
    checklist_freios = models.BooleanField(default=False, verbose_name='Freios Conferidos')
    checklist_suspensao = models.BooleanField(default=False, verbose_name='Suspensão Conferida')
    checklist_bateria = models.BooleanField(default=False, verbose_name='Bateria Conferida')
    checklist_luzes = models.BooleanField(default=False, verbose_name='Luzes Conferidas')
    checklist_arrefecimento = models.BooleanField(default=False, verbose_name='Arrefecimento Conferido')
    checklist_entrada_saida = models.BooleanField(default=False, verbose_name='Entrada/Saída Conferida')
    observacao_interna = models.TextField(blank=True, verbose_name='Observação Interna da Execução')
    checklist_material_separado = models.BooleanField(default=False, verbose_name='Material Separado')
    checklist_peca_medida = models.BooleanField(default=False, verbose_name='Peça Medida')
    checklist_servico_iniciado = models.BooleanField(default=False, verbose_name='Serviço Iniciado')
    checklist_conferencia_final = models.BooleanField(default=False, verbose_name='Conferência Final')
    checklist_pronto_entrega = models.BooleanField(default=False, verbose_name='Pronto para Entrega')
    producao_inicio = models.DateTimeField(null=True, blank=True, verbose_name='Início da Execução')
    producao_fim = models.DateTimeField(null=True, blank=True, verbose_name='Fim da Execução')
    materiais_baixados = models.BooleanField(default=False, verbose_name='Materiais/Peças Baixados')
    data_entrega = models.DateTimeField(null=True, blank=True, verbose_name='Data de Entrega')
    recebido_por = models.CharField(max_length=150, blank=True, verbose_name='Recebido Por')
    documento_recebedor = models.CharField(max_length=30, blank=True, verbose_name='Documento do Recebedor')
    custo_material = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Custo de Material/Peça')
    custo_mao_obra = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Custo de Mão de Obra')
    custo_terceiros = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Custo de Terceiros')
    margem_percentual = models.DecimalField(max_digits=6, decimal_places=2, default=30, verbose_name='Margem (%)')
    desconto = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Desconto')
    valor_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor Total')
    forma_pagamento_orcamento = models.CharField(
        max_length=20,
        choices=FORMA_ORCAMENTO_CHOICES,
        default='A_VISTA',
        verbose_name='Forma de Pagamento do Orçamento',
    )
    parcelas_orcamento = models.PositiveSmallIntegerField(default=1, verbose_name='Parcelas do Orçamento')
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Responsável')

    class Meta:
        verbose_name = 'Ordem de Serviço'
        verbose_name_plural = 'Ordens de Serviço'
        ordering = ['prazo_entrega', '-data_abertura']

    def __str__(self):
        return f'OS #{self.numero} - {self.cliente.nome}'

    @property
    def custo_total(self):
        return self.valor_materiais_total + self.custo_terceiros

    @property
    def saldo_pago(self):
        return self.pagamentos.filter(status='PAGO').aggregate(
            total=models.Sum('valor')
        )['total'] or Decimal('0.00')

    @property
    def saldo_pendente(self):
        total_pendente = self.pagamentos.filter(status='PENDENTE').aggregate(
            total=models.Sum('valor')
        )['total']
        if total_pendente is not None:
            return total_pendente
        return max(self.valor_total - self.saldo_pago, Decimal('0.00'))

    @property
    def valor_parcela_orcamento(self):
        parcelas = self.parcelas_orcamento or 1
        return self.valor_total / Decimal(parcelas)

    @property
    def valor_servicos_total(self):
        itens = self.itens_servico.all() if self.pk else []
        total_itens = sum((item.subtotal for item in itens), Decimal('0.00'))
        if total_itens > 0:
            return total_itens
        return self.servico.valor_base

    @property
    def valor_materiais_total(self):
        itens = self.itens_material.all() if self.pk else []
        total_itens = sum((item.subtotal for item in itens), Decimal('0.00'))
        if total_itens > 0:
            return total_itens
        return self.custo_material

    @property
    def orcamento_parcelado(self):
        return self.forma_pagamento_orcamento in ['CARTAO', 'BOLETO'] and self.parcelas_orcamento > 1

    @property
    def pagamento_registrado(self):
        return self.pagamentos.exclude(status='CANCELADO').exists()

    @property
    def pagamento_pendente_registrado(self):
        return self.pagamentos.filter(status='PENDENTE').exists()

    @property
    def pagamento_quitado(self):
        return self.saldo_pendente <= Decimal('0.00')

    @property
    def esta_atrasada(self):
        from django.utils import timezone
        return bool(
            self.prazo_entrega
            and self.prazo_entrega < timezone.localdate()
            and self.status not in ['ENTREGUE', 'CANCELADO']
        )

    @property
    def tempo_producao(self):
        if not self.producao_inicio:
            return None
        fim = self.producao_fim
        if not fim:
            from django.utils import timezone
            fim = timezone.now()
        return fim - self.producao_inicio

    def calcular_valor_total(self):
        base = self.valor_servicos_total + self.custo_total
        total = base - self.desconto
        return max(total, Decimal('0.00'))

    @property
    def desconto_avista(self):
        return Decimal('0.00')

    @property
    def desconto_total_orcamento(self):
        return self.desconto

    def save(self, *args, **kwargs):
        self.custo_mao_obra = Decimal('0.00')
        self.margem_percentual = Decimal('0.00')
        if self.pk:
            self.custo_material = self.valor_materiais_total
        if self.forma_pagamento_orcamento not in ['CARTAO', 'BOLETO']:
            self.parcelas_orcamento = 1
        else:
            self.parcelas_orcamento = max(1, min(self.parcelas_orcamento or 1, 3))
        self.valor_total = self.calcular_valor_total()
        super().save(*args, **kwargs)

    @classmethod
    def gerar_numero(cls):
        import datetime
        hoje = datetime.date.today()
        prefixo = hoje.strftime('%Y%m')
        ultima = cls.objects.filter(numero__startswith=prefixo).order_by('-numero').first()
        seq = int(ultima.numero[-4:]) + 1 if ultima else 1
        return f'{prefixo}{seq:04d}'


class OrdemServicoItem(models.Model):
    ordem = models.ForeignKey(
        OrdemServico, on_delete=models.CASCADE,
        related_name='itens_servico', verbose_name='Ordem de Serviço'
    )
    servico = models.ForeignKey(
        ServicoPeca, on_delete=models.PROTECT,
        related_name='itens_ordem', verbose_name='Serviço'
    )
    descricao = models.CharField(max_length=180, blank=True, verbose_name='Descrição')
    quantidade = models.DecimalField(max_digits=10, decimal_places=2, default=1, verbose_name='Quantidade')
    valor_unitario = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor Unitário')

    class Meta:
        verbose_name = 'Item de Serviço'
        verbose_name_plural = 'Itens de Serviço'
        ordering = ['id']

    def __str__(self):
        return f'{self.servico.nome} - {self.quantidade}x'

    @property
    def subtotal(self):
        return self.quantidade * self.valor_unitario


class OrdemServicoMaterial(models.Model):
    ordem = models.ForeignKey(
        OrdemServico, on_delete=models.CASCADE,
        related_name='itens_material', verbose_name='Ordem de Serviço'
    )
    material = models.ForeignKey(
        Material, on_delete=models.PROTECT,
        related_name='itens_ordem', verbose_name='Material'
    )
    descricao = models.CharField(max_length=180, blank=True, verbose_name='Descrição')
    quantidade = models.DecimalField(max_digits=12, decimal_places=2, default=1, verbose_name='Quantidade')
    valor_unitario = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Valor Unitário')

    class Meta:
        verbose_name = 'Item de Material'
        verbose_name_plural = 'Itens de Material'
        ordering = ['id']

    def __str__(self):
        return f'{self.material.nome} - {self.quantidade} {self.material.unidade}'

    @property
    def subtotal(self):
        return self.quantidade * self.valor_unitario


class Pagamento(models.Model):
    STATUS_CHOICES = [
        ('PENDENTE', 'Pendente'),
        ('PAGO', 'Pago'),
        ('CANCELADO', 'Cancelado'),
    ]
    FORMA_CHOICES = [
        ('PIX', 'PIX'),
        ('CARTAO', 'Cartão'),
        ('DINHEIRO', 'Dinheiro'),
        ('BOLETO', 'Boleto'),
    ]
    ordem = models.ForeignKey(
        OrdemServico, on_delete=models.CASCADE,
        related_name='pagamentos', verbose_name='Ordem de Serviço'
    )
    data_pagamento = models.DateField(verbose_name='Data')
    data_vencimento = models.DateField(null=True, blank=True, verbose_name='Vencimento')
    forma_pagamento = models.CharField(max_length=20, choices=FORMA_CHOICES, verbose_name='Forma de Pagamento')
    parcelas = models.PositiveSmallIntegerField(default=1, verbose_name='Parcelas')
    valor = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PAGO', verbose_name='Status')
    comprovante = models.FileField(upload_to='pagamentos/comprovantes/', blank=True, null=True, verbose_name='Comprovante')
    nota_fiscal_emitida = models.BooleanField(default=False, verbose_name='Nota Fiscal Emitida')
    numero_nota_fiscal = models.CharField(max_length=50, blank=True, verbose_name='Número da NF')
    data_emissao_nota = models.DateField(null=True, blank=True, verbose_name='Data de Emissão da NF')
    arquivo_nota_fiscal = models.FileField(upload_to='pagamentos/notas/', blank=True, null=True, verbose_name='Arquivo da NF')
    data_ultimo_contato = models.DateField(null=True, blank=True, verbose_name='Último Contato')
    observacao_cobranca = models.TextField(blank=True, verbose_name='Observação de Cobrança')
    observacoes = models.TextField(blank=True, verbose_name='Observações')

    class Meta:
        verbose_name = 'Pagamento'
        verbose_name_plural = 'Pagamentos'
        ordering = ['-data_pagamento']

    def __str__(self):
        return f'R$ {self.valor} - OS #{self.ordem.numero}'

    @property
    def esta_atrasado(self):
        from django.utils import timezone
        return bool(self.status == 'PENDENTE' and self.data_vencimento and self.data_vencimento < timezone.localdate())

    def save(self, *args, **kwargs):
        if self.forma_pagamento not in ['CARTAO', 'BOLETO']:
            self.parcelas = 1
        else:
            self.parcelas = max(1, min(self.parcelas or 1, 3))
        super().save(*args, **kwargs)


class OrdemFaturamento(models.Model):
    STATUS_CHOICES = [
        ('PENDENTE_NF', 'Pendente de NF'),
        ('NF_EMITIDA', 'NF emitida'),
        ('CANCELADA', 'Cancelada'),
    ]

    numero = models.CharField(max_length=20, unique=True, verbose_name='Número')
    ordem = models.ForeignKey(
        OrdemServico, on_delete=models.CASCADE,
        related_name='faturamentos', verbose_name='Ordem de Serviço'
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDENTE_NF', verbose_name='Status')
    valor = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Valor')
    forma_pagamento = models.CharField(
        max_length=20,
        choices=OrdemServico.FORMA_ORCAMENTO_CHOICES,
        default='A_VISTA',
        verbose_name='Forma de Pagamento',
    )
    parcelas = models.PositiveSmallIntegerField(default=1, verbose_name='Parcelas')
    observacao_fiscal = models.TextField(blank=True, verbose_name='Observação Fiscal')
    numero_nota_fiscal = models.CharField(max_length=50, blank=True, verbose_name='Número da NF')
    data_emissao_nota = models.DateField(null=True, blank=True, verbose_name='Data de Emissão da NF')
    arquivo_nota_fiscal = models.FileField(upload_to='faturamento/notas/', blank=True, null=True, verbose_name='Arquivo da NF')
    usuario_gerou = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='ordens_faturamento_geradas', verbose_name='Usuário que Gerou'
    )
    usuario_emitou_nf = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='ordens_faturamento_emitidas', verbose_name='Usuário que Informou NF'
    )
    data_geracao = models.DateTimeField(auto_now_add=True, verbose_name='Data de Geração')
    atualizado_em = models.DateTimeField(auto_now=True, verbose_name='Atualizado em')

    class Meta:
        verbose_name = 'Ordem de Faturamento'
        verbose_name_plural = 'Ordens de Faturamento'
        ordering = ['-data_geracao']

    def __str__(self):
        return f'OF #{self.numero} - OS #{self.ordem.numero}'

    @classmethod
    def gerar_numero(cls):
        import datetime
        hoje = datetime.date.today()
        prefixo = f'OF{hoje.strftime("%Y%m")}'
        ultima = cls.objects.filter(numero__startswith=prefixo).order_by('-numero').first()
        seq = int(ultima.numero[-4:]) + 1 if ultima else 1
        return f'{prefixo}{seq:04d}'

    @property
    def ativa(self):
        return self.status != 'CANCELADA'

    @property
    def nf_emitida(self):
        return self.status == 'NF_EMITIDA'

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = self.gerar_numero()
        if self.forma_pagamento not in ['CARTAO', 'BOLETO']:
            self.parcelas = 1
        else:
            self.parcelas = max(1, min(self.parcelas or 1, 3))
        super().save(*args, **kwargs)


class RegistroAtividade(models.Model):
    ACAO_CHOICES = [
        ('OS_CRIADA', 'OS criada'),
        ('STATUS_ALTERADO', 'Status alterado'),
        ('PAGAMENTO_GERADO', 'Pagamento gerado'),
        ('PAGAMENTO_EDITADO', 'Pagamento editado'),
        ('PAGAMENTO_EXCLUIDO', 'Pagamento excluído'),
        ('ENTREGA_REGISTRADA', 'Entrega registrada'),
        ('FATURAMENTO_GERADO', 'Ordem de faturamento gerada'),
        ('FATURAMENTO_EDITADO', 'Ordem de faturamento editada'),
        ('FATURAMENTO_CANCELADO', 'Ordem de faturamento cancelada'),
        ('NF_INFORMADA', 'Nota fiscal informada'),
    ]

    ordem = models.ForeignKey(
        OrdemServico, on_delete=models.CASCADE,
        related_name='atividades', verbose_name='Ordem de Serviço'
    )
    pagamento = models.ForeignKey(
        Pagamento, on_delete=models.SET_NULL,
        related_name='atividades', null=True, blank=True,
        verbose_name='Pagamento'
    )
    usuario = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Usuário'
    )
    acao = models.CharField(max_length=30, choices=ACAO_CHOICES, verbose_name='Ação')
    descricao = models.TextField(blank=True, verbose_name='Descrição')
    criado_em = models.DateTimeField(auto_now_add=True, verbose_name='Criado em')

    class Meta:
        verbose_name = 'Registro de Atividade'
        verbose_name_plural = 'Registros de Atividade'
        ordering = ['-criado_em']

    def __str__(self):
        usuario = self.usuario.username if self.usuario else 'Sistema'
        return f'{self.get_acao_display()} - OS #{self.ordem.numero} - {usuario}'
