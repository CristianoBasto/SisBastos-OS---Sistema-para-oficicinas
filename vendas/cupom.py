"""
Geração de cupom fiscal simplificado em PDF usando ReportLab
"""
from io import BytesIO
from reportlab.lib.pagesizes import A6
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.pdfgen import canvas
from datetime import datetime


def gerar_cupom_pdf(venda, itens):
    """Gera o cupom de venda em PDF e retorna um BytesIO."""
    buffer = BytesIO()

    # Largura do cupom: 80mm (padrão de impressora térmica)
    largura = 80 * mm
    # Altura dinâmica baseada nos itens
    altura_base = 160 * mm
    altura_itens = len(list(itens)) * 12 * mm
    altura = altura_base + altura_itens

    c = canvas.Canvas(buffer, pagesize=(largura, altura))
    y = altura - 8 * mm  # posição vertical inicial

    def linha(texto, tamanho=8, bold=False, alinhamento='L', cor=colors.black):
        c.setFillColor(cor)
        if bold:
            c.setFont('Helvetica-Bold', tamanho)
        else:
            c.setFont('Helvetica', tamanho)
        if alinhamento == 'C':
            c.drawCentredString(largura / 2, y, texto)
        elif alinhamento == 'R':
            c.drawRightString(largura - 4 * mm, y, texto)
        else:
            c.drawString(4 * mm, y, texto)

    def separador():
        nonlocal y
        c.setStrokeColor(colors.grey)
        c.setLineWidth(0.3)
        c.line(4 * mm, y, largura - 4 * mm, y)
        y -= 4 * mm

    def pular(n=4):
        nonlocal y
        y -= n * mm

    # ── Cabeçalho ────────────────────────────────────────────────────────────
    linha('DISTRIBUIDORA DE BEBIDAS', 10, bold=True, alinhamento='C')
    pular(5)
    linha('CNPJ: 00.000.000/0001-00', 7, alinhamento='C')
    pular(4)
    linha('Rua das Bebidas, 123 - Centro', 7, alinhamento='C')
    pular(4)
    linha('Tel: (00) 0000-0000', 7, alinhamento='C')
    pular(5)
    separador()

    linha('CUPOM DE VENDA', 9, bold=True, alinhamento='C')
    pular(5)
    linha(f'Venda Nº: {venda.numero}', 8, bold=True)
    pular(4)
    linha(f'Data: {venda.data_venda.strftime("%d/%m/%Y %H:%M")}', 7)
    pular(4)
    linha(f'Cliente: {venda.comprador.nome}', 7)
    pular(4)
    linha(f'CPF: {venda.comprador.cpf}', 7)
    pular(5)
    separador()

    # ── Itens ────────────────────────────────────────────────────────────────
    linha('ITENS', 8, bold=True)
    pular(5)

    col_desc = 42 * mm
    col_qtd = 10 * mm
    col_vl = 14 * mm
    col_total = 14 * mm

    # Cabeçalho da tabela
    c.setFont('Helvetica-Bold', 7)
    c.drawString(4 * mm, y, 'Descrição')
    c.drawString(col_desc, y, 'Qtd')
    c.drawString(col_desc + col_qtd, y, 'Vlr Un')
    c.drawRightString(largura - 4 * mm, y, 'Total')
    pular(4)
    separador()

    for item in itens:
        c.setFont('Helvetica', 7)
        nome = item.produto.nome[:28]
        c.drawString(4 * mm, y, nome)
        c.drawString(col_desc, y, f'{item.quantidade:g}')
        c.drawString(col_desc + col_qtd, y, f'R${item.preco_unitario:.2f}')
        c.drawRightString(largura - 4 * mm, y, f'R${item.subtotal:.2f}')
        pular(5)

    separador()

    # ── Totais ───────────────────────────────────────────────────────────────
    c.setFont('Helvetica', 8)
    c.drawString(4 * mm, y, 'Subtotal:')
    c.drawRightString(largura - 4 * mm, y, f'R$ {venda.subtotal:.2f}')
    pular(5)

    if venda.desconto > 0:
        c.setFont('Helvetica', 8)
        c.drawString(4 * mm, y, 'Desconto:')
        c.drawRightString(largura - 4 * mm, y, f'- R$ {venda.desconto:.2f}')
        pular(5)

    c.setFont('Helvetica-Bold', 10)
    c.drawString(4 * mm, y, 'TOTAL:')
    c.drawRightString(largura - 4 * mm, y, f'R$ {venda.total:.2f}')
    pular(6)

    c.setFont('Helvetica', 8)
    c.drawString(4 * mm, y, f'Pagamento: {venda.forma_pagamento.nome}')
    pular(4)
    separador()

    # ── Rodapé ───────────────────────────────────────────────────────────────
    if venda.observacoes:
        c.setFont('Helvetica', 7)
        c.drawString(4 * mm, y, f'Obs: {venda.observacoes[:60]}')
        pular(5)

    c.setFont('Helvetica', 7)
    c.drawCentredString(largura / 2, y, 'Obrigado pela preferência!')
    pular(4)
    c.setFont('Helvetica', 6)
    c.drawCentredString(largura / 2, y, 'Este não é um documento fiscal')
    pular(4)
    c.drawCentredString(largura / 2, y, f'Emitido em: {datetime.now().strftime("%d/%m/%Y %H:%M:%S")}')

    c.save()
    buffer.seek(0)
    return buffer
