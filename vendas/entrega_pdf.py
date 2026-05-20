from django.utils import timezone

from .orcamento_pdf import (
    PAGE_HEIGHT,
    PAGE_WIDTH,
    MARGIN,
    _build_pdf,
    _hline,
    _line,
    _new_page,
    _rect,
    _stroke_rect,
)


def gerar_comprovante_entrega_pdf(ordem):
    commands, y = _new_page()
    commands.append(_rect(0, PAGE_HEIGHT - 92, PAGE_WIDTH, 92, (0.96, 0.97, 0.98)))
    commands.append(_line("COMPROVANTE DE ENTREGA", MARGIN, PAGE_HEIGHT - 38, 18, True, (0.08, 0.10, 0.12)))
    commands.append(_line(f"OS #{ordem.numero}", PAGE_WIDTH - 150, PAGE_HEIGHT - 38, 13, True, (0.08, 0.10, 0.12)))
    commands.append(_line("G2 Torneadora", MARGIN, PAGE_HEIGHT - 60, 9, False, (0.36, 0.40, 0.44)))
    y = PAGE_HEIGHT - 122

    box_w = PAGE_WIDTH - (MARGIN * 2)
    commands.append(_stroke_rect(MARGIN, y - 126, box_w, 126))
    linhas = [
        ("Cliente", f"#{ordem.cliente.codigo} - {ordem.cliente.nome}"),
        ("Documento", ordem.cliente.documento or "-"),
        ("Servico", ordem.titulo),
        ("Status", ordem.get_status_display()),
        ("Data entrega", ordem.data_entrega.strftime("%d/%m/%Y %H:%M") if ordem.data_entrega else timezone.now().strftime("%d/%m/%Y %H:%M")),
        ("Recebido por", ordem.recebido_por or "-"),
        ("Documento recebedor", ordem.documento_recebedor or "-"),
    ]
    linha_y = y - 20
    for label, valor in linhas:
        commands.append(_line(label, MARGIN + 12, linha_y, 9, True, (0.36, 0.40, 0.44)))
        commands.append(_line(str(valor)[:82], MARGIN + 132, linha_y, 9))
        linha_y -= 16

    y -= 160
    commands.append(_line("Itens entregues", MARGIN, y, 11, True, (0.08, 0.10, 0.12)))
    y -= 20
    for item in ordem.itens_servico.select_related("servico")[:10]:
        commands.append(_line((item.descricao or item.servico.nome)[:70], MARGIN, y, 9))
        commands.append(_line(f"{item.quantidade:.2f}", PAGE_WIDTH - 110, y, 9))
        y -= 15
    if not ordem.itens_servico.exists():
        commands.append(_line(ordem.titulo[:70], MARGIN, y, 9))
        y -= 15

    sign_y = 96
    commands.append(_hline(MARGIN + 20, MARGIN + 240, sign_y))
    commands.append(_hline(PAGE_WIDTH - MARGIN - 240, PAGE_WIDTH - MARGIN - 20, sign_y))
    commands.append(_line("Responsavel G2", MARGIN + 86, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))
    commands.append(_line("Recebedor", PAGE_WIDTH - MARGIN - 154, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))

    return _build_pdf([b"".join(commands)])
