from django.utils import timezone

from .orcamento_pdf import (
    PAGE_HEIGHT,
    PAGE_WIDTH,
    MARGIN,
    _build_pdf,
    _hline,
    _line,
    _money,
    _new_page,
    _rect,
    _section_header,
    _stroke_rect,
    _wrapped,
)


def gerar_ordem_faturamento_pdf(faturamento):
    ordem = faturamento.ordem
    cliente = ordem.cliente
    commands, y = _new_page()
    commands.append(_rect(0, PAGE_HEIGHT - 116, PAGE_WIDTH, 116, (0.98, 0.985, 0.99)))
    commands.append(b"q 190 0 0 86 48 738 cm /ImLogo Do Q\n")
    commands.append(_line("ORDEM DE FATURAMENTO", MARGIN + 250, PAGE_HEIGHT - 48, 17, True, (0.10, 0.13, 0.16)))
    commands.append(_line("Documento interno para emissao de nota fiscal", MARGIN + 250, PAGE_HEIGHT - 68, 9, False, (0.40, 0.44, 0.48)))
    commands.append(_line(f"OF #{faturamento.numero}", MARGIN + 250, PAGE_HEIGHT - 88, 11, True, (0.88, 0.12, 0.16)))
    y = PAGE_HEIGHT - 144

    box_w = PAGE_WIDTH - (MARGIN * 2)
    commands.extend(_section_header("DADOS DO CLIENTE", MARGIN, y, box_w))
    y -= 36
    commands.append(_stroke_rect(MARGIN, y - 88, box_w, 96))
    linhas = [
        ("Cliente", f"#{cliente.codigo} - {cliente.nome}"),
        ("Documento", cliente.documento or "-"),
        ("Endereco", cliente.endereco or "-"),
        ("Cidade", cliente.cidade or "-"),
        ("Responsavel", cliente.responsavel or "-"),
    ]
    ly = y - 14
    for label, valor in linhas:
        commands.append(_line(label, MARGIN + 12, ly, 8, True, (0.36, 0.40, 0.44)))
        commands.append(_line(str(valor)[:78], MARGIN + 92, ly, 8))
        ly -= 15
    commands.append(_line("Telefone", MARGIN + 360, y - 14, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line(cliente.telefone or "-", MARGIN + 420, y - 14, 8))
    y -= 124

    commands.extend(_section_header("DADOS PARA FATURAMENTO", MARGIN, y, box_w))
    y -= 36
    commands.append(_stroke_rect(MARGIN, y - 88, box_w, 96))
    forma = faturamento.get_forma_pagamento_display()
    if faturamento.parcelas > 1:
        forma = f"{forma} - {faturamento.parcelas}x"
    dados = [
        ("OS", f"#{ordem.numero}"),
        ("Servico principal", ordem.titulo),
        ("Status OF", faturamento.get_status_display()),
        ("Forma pagamento", forma),
        ("Valor", _money(faturamento.valor)),
    ]
    ly = y - 14
    for label, valor in dados:
        commands.append(_line(label, MARGIN + 12, ly, 8, True, (0.36, 0.40, 0.44)))
        commands.append(_line(str(valor)[:70], MARGIN + 118, ly, 8))
        ly -= 15
    commands.append(_line("Gerado por", MARGIN + 360, y - 14, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line(faturamento.usuario_gerou.username if faturamento.usuario_gerou else "-", MARGIN + 430, y - 14, 8))
    commands.append(_line("Data", MARGIN + 360, y - 29, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line(timezone.localtime(faturamento.data_geracao).strftime("%d/%m/%Y %H:%M"), MARGIN + 430, y - 29, 8))
    y -= 124

    commands.extend(_section_header("SERVICOS E MATERIAIS", MARGIN, y, box_w))
    y -= 32
    commands.append(_line("Descricao", MARGIN + 8, y, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Qtd", PAGE_WIDTH - 190, y, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Valor", PAGE_WIDTH - 128, y, 8, True, (0.36, 0.40, 0.44)))
    y -= 10
    commands.append(_hline(MARGIN, PAGE_WIDTH - MARGIN, y))
    y -= 15
    for item in ordem.itens_servico.select_related("servico")[:8]:
        commands.append(_line((item.descricao or item.servico.nome)[:62], MARGIN + 8, y, 8))
        commands.append(_line(f"{item.quantidade:.2f}", PAGE_WIDTH - 190, y, 8))
        commands.append(_line(_money(item.subtotal), PAGE_WIDTH - 140, y, 8, True))
        y -= 14
    for item in ordem.itens_material.select_related("material")[:8]:
        commands.append(_line((item.descricao or item.material.nome)[:62], MARGIN + 8, y, 8))
        commands.append(_line(f"{item.quantidade:.2f}", PAGE_WIDTH - 190, y, 8))
        commands.append(_line(_money(item.subtotal), PAGE_WIDTH - 140, y, 8, True))
        y -= 14
    y -= 12

    commands.extend(_section_header("OBSERVACAO FISCAL", MARGIN, y, box_w))
    wrapped, y = _wrapped(faturamento.observacao_fiscal or "Emitir nota fiscal conforme dados desta ordem de faturamento.", MARGIN + 10, y - 30, width=90, size=9, line_height=12)
    commands.extend(wrapped[:6])

    sign_y = 72
    commands.append(_hline(MARGIN + 22, MARGIN + 230, sign_y))
    commands.append(_hline(PAGE_WIDTH - MARGIN - 230, PAGE_WIDTH - MARGIN - 22, sign_y))
    commands.append(_line("Responsavel financeiro", MARGIN + 72, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))
    commands.append(_line("Emissao da nota fiscal", PAGE_WIDTH - MARGIN - 172, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))
    commands.append(_line("G2 Torneadora", MARGIN, 20, 8, True, (0.32, 0.36, 0.40)))

    return _build_pdf([b"".join(commands)])
