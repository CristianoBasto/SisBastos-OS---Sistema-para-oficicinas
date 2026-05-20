from decimal import Decimal
from django.utils import timezone

from .orcamento_pdf import (
    PAGE_HEIGHT,
    PAGE_WIDTH,
    MARGIN,
    _build_pdf,
    _hline,
    _line,
    _money,
    _rect,
    _stroke_rect,
)


def _novo_conteudo():
    commands = [
        _rect(0, PAGE_HEIGHT - 126, PAGE_WIDTH, 126, (0.98, 0.985, 0.99)),
        b"q 190 0 0 86 48 738 cm /ImLogo Do Q\n",
        _line("RELATORIO DE PAGAMENTOS", MARGIN + 260, PAGE_HEIGHT - 62, 17, True, (0.10, 0.13, 0.16)),
        _line(f"Gerado em {timezone.localdate().strftime('%d/%m/%Y')}", MARGIN + 260, PAGE_HEIGHT - 82, 9, False, (0.40, 0.44, 0.48)),
        _rect(MARGIN + 260, PAGE_HEIGHT - 95, 190, 3, (0.88, 0.12, 0.16)),
    ]
    return commands, PAGE_HEIGHT - 154


def _label_status(pagamento):
    return dict(pagamento.STATUS_CHOICES).get(pagamento.status, pagamento.status)


def _label_forma(pagamento):
    return dict(pagamento.FORMA_CHOICES).get(pagamento.forma_pagamento, pagamento.forma_pagamento)


def gerar_relatorio_pagamentos_pdf(pagamentos, filtros):
    pages = []
    commands, y = _novo_conteudo()
    total = sum((p.valor for p in pagamentos), Decimal("0.00"))

    commands.append(_rect(MARGIN, y - 52, PAGE_WIDTH - (MARGIN * 2), 62, (0.08, 0.10, 0.12)))
    commands.append(_line("Resumo", MARGIN + 14, y - 13, 12, True, (1, 1, 1)))
    commands.append(_line(f"Pagamentos: {len(pagamentos)}", MARGIN + 14, y - 33, 10, False, (0.92, 0.94, 0.96)))
    commands.append(_line(f"Total: {_money(total)}", PAGE_WIDTH - 200, y - 33, 13, True, (1, 1, 1)))
    y -= 82

    commands.append(_stroke_rect(MARGIN, y - 24, PAGE_WIDTH - (MARGIN * 2), 28))
    commands.append(_line("Data", MARGIN + 8, y - 12, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line("OS", MARGIN + 66, y - 12, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Fornecedor/Cliente", MARGIN + 116, y - 12, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Forma", MARGIN + 292, y - 12, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Status", MARGIN + 365, y - 12, 8, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Valor", PAGE_WIDTH - 96, y - 12, 8, True, (0.36, 0.40, 0.44)))
    y -= 36

    for pagamento in pagamentos:
        if y < 72:
            commands.append(_line("G2 Torneadora", MARGIN, 32, 8, True, (0.32, 0.36, 0.40)))
            pages.append(b"".join(commands))
            commands, y = _novo_conteudo()
            commands.append(_line("Continuação do relatório", MARGIN, y, 11, True))
            y -= 24

        commands.append(_hline(MARGIN, PAGE_WIDTH - MARGIN, y + 10, (0.88, 0.89, 0.90), 0.4))
        commands.append(_line(pagamento.data_pagamento.strftime("%d/%m/%Y"), MARGIN + 8, y, 8))
        commands.append(_line(f"#{pagamento.ordem.numero}", MARGIN + 66, y, 8))
        commands.append(_line(pagamento.ordem.cliente.nome[:32], MARGIN + 116, y, 8))
        commands.append(_line(_label_forma(pagamento), MARGIN + 292, y, 8))
        commands.append(_line(_label_status(pagamento), MARGIN + 365, y, 8))
        commands.append(_line(_money(pagamento.valor), PAGE_WIDTH - 112, y, 8, True))
        y -= 18

    if not pagamentos:
        commands.append(_line("Nenhum pagamento encontrado para os filtros selecionados.", MARGIN + 12, y, 10))

    commands.append(_line("G2 Torneadora", MARGIN, 32, 8, True, (0.32, 0.36, 0.40)))
    pages.append(b"".join(commands))
    return _build_pdf(pages)


def gerar_recibo_pagamento_pdf(pagamento):
    commands, y = _novo_conteudo()
    commands.append(_rect(MARGIN, y - 42, PAGE_WIDTH - (MARGIN * 2), 52, (0.08, 0.10, 0.12)))
    commands.append(_line("RECIBO DE PAGAMENTO", MARGIN + 14, y - 14, 16, True, (1, 1, 1)))
    commands.append(_line(f"OS #{pagamento.ordem.numero}", PAGE_WIDTH - 150, y - 14, 12, True, (1, 1, 1)))
    y -= 74

    rows = [
        ("Cliente", pagamento.ordem.cliente.nome),
        ("Documento", pagamento.ordem.cliente.documento or "-"),
        ("Data do pagamento", pagamento.data_pagamento.strftime("%d/%m/%Y")),
        ("Forma", _label_forma(pagamento)),
        ("Parcelas", f"{pagamento.parcelas}x"),
        ("Status", _label_status(pagamento)),
        ("Valor recebido", _money(pagamento.valor)),
        ("Saldo pendente da OS", _money(pagamento.ordem.saldo_pendente)),
        ("Nota fiscal", pagamento.numero_nota_fiscal if pagamento.nota_fiscal_emitida else "Nao emitida"),
    ]

    commands.append(_stroke_rect(MARGIN, y - 220, PAGE_WIDTH - (MARGIN * 2), 232))
    for label, value in rows:
        commands.append(_line(label, MARGIN + 16, y, 10, True, (0.36, 0.40, 0.44)))
        commands.append(_line(value, MARGIN + 150, y, 10))
        y -= 22

    y -= 24
    commands.append(_line("Declaramos o recebimento do valor acima referente aos servicos descritos na ordem de servico.", MARGIN, y, 10))
    y -= 72
    commands.append(_hline(MARGIN + 60, MARGIN + 240, y))
    commands.append(_hline(PAGE_WIDTH - MARGIN - 240, PAGE_WIDTH - MARGIN - 60, y))
    commands.append(_line("G2 Torneadora", MARGIN + 105, y - 14, 8))
    commands.append(_line("Cliente", PAGE_WIDTH - MARGIN - 160, y - 14, 8))
    commands.append(_line("G2 Torneadora", MARGIN, 32, 8, True, (0.32, 0.36, 0.40)))
    return _build_pdf([b"".join(commands)])
