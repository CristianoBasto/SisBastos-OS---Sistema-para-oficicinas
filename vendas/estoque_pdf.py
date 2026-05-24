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
    _stroke_rect,
)


def _qtd(value):
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _nova_pagina(titulo, subtitulo):
    commands, y = _new_page()
    commands.append(_rect(0, PAGE_HEIGHT - 96, PAGE_WIDTH, 96, (0.96, 0.97, 0.98)))
    commands.append(_line(titulo, MARGIN, PAGE_HEIGHT - 42, 18, True, (0.08, 0.10, 0.12)))
    commands.append(_line(subtitulo, MARGIN, PAGE_HEIGHT - 62, 9, False, (0.36, 0.40, 0.44)))
    commands.append(_rect(MARGIN, PAGE_HEIGHT - 76, 190, 3, (0.88, 0.12, 0.16)))
    return commands, PAGE_HEIGHT - 124


def gerar_relatorio_estoque_pdf(context):
    periodo = f"{context['inicio_mes'].strftime('%d/%m/%Y')} a {context['fim_mes'].strftime('%d/%m/%Y')}"
    subtitulo = f"Periodo: {periodo} | Gerado em {timezone.localtime().strftime('%d/%m/%Y %H:%M')}"
    pages = []
    commands, y = _nova_pagina("RELATORIO DE ESTOQUE", subtitulo)

    box_w = PAGE_WIDTH - (MARGIN * 2)
    commands.append(_rect(MARGIN, y - 74, box_w, 84, (0.08, 0.10, 0.12)))
    commands.append(_line("Resumo financeiro do estoque", MARGIN + 14, y - 14, 12, True, (1, 1, 1)))
    commands.append(_line("Valor em estoque", MARGIN + 14, y - 38, 8, False, (0.86, 0.88, 0.90)))
    commands.append(_line(_money(context["valor_total_estoque"]), MARGIN + 14, y - 58, 13, True, (1, 1, 1)))
    commands.append(_line("Valor movimentado", MARGIN + 190, y - 38, 8, False, (0.86, 0.88, 0.90)))
    commands.append(_line(_money(context["valor_total_movimentado"]), MARGIN + 190, y - 58, 13, True, (1, 1, 1)))
    commands.append(_line("Materiais/pecas movimentados", MARGIN + 360, y - 38, 8, False, (0.86, 0.88, 0.90)))
    commands.append(_line(str(context["materiais_movimentados"]), MARGIN + 360, y - 58, 13, True, (1, 1, 1)))
    y -= 106

    resumo = [
        ("Entradas", context["resumo_tipos"]["ENTRADA"]["quantidade"], context["resumo_tipos"]["ENTRADA"]["valor"]),
        ("Baixas por OS", context["resumo_tipos"]["BAIXA_OS"]["quantidade"], context["resumo_tipos"]["BAIXA_OS"]["valor"]),
        ("Ajustes", context["resumo_tipos"]["AJUSTE"]["quantidade"], context["resumo_tipos"]["AJUSTE"]["valor"]),
        ("Estoque baixo", context["materiais_baixo_qtd"], None),
    ]
    col_w = box_w / 4
    for idx, (label, qtd, valor) in enumerate(resumo):
        x = int(MARGIN + idx * col_w)
        commands.append(_stroke_rect(x, y - 52, int(col_w) - 8, 58))
        commands.append(_line(label, x + 10, y - 14, 8, True, (0.36, 0.40, 0.44)))
        commands.append(_line(_qtd(qtd) if valor is not None else str(qtd), x + 10, y - 32, 10, True))
        if valor is not None:
            commands.append(_line(_money(valor), x + 10, y - 48, 9, False, (0.36, 0.40, 0.44)))
    y -= 84

    def cabecalho_tabela(ypos):
        commands.append(_rect(MARGIN, ypos - 18, box_w, 24, (0.96, 0.97, 0.98)))
        commands.append(_stroke_rect(MARGIN, ypos - 18, box_w, 24))
        headers = [
            ("Data", MARGIN + 8),
            ("Material/Peca", MARGIN + 82),
            ("Tipo", MARGIN + 214),
            ("Qtd", MARGIN + 300),
            ("Vlr unit.", MARGIN + 350),
            ("Vlr mov.", MARGIN + 414),
            ("Atual", MARGIN + 486),
        ]
        for label, x in headers:
            commands.append(_line(label, x, ypos - 10, 7, True, (0.36, 0.40, 0.44)))

    cabecalho_tabela(y)
    y -= 38

    linhas = context["movimentacoes"][:120]
    if not linhas:
        commands.append(_line("Nenhuma movimentacao encontrada no periodo.", MARGIN + 8, y, 9))
        y -= 16

    for mov in linhas:
        if y < 52:
            commands.append(_line("SisBastos OS", MARGIN, 22, 8, True, (0.32, 0.36, 0.40)))
            pages.append(b"".join(commands))
            commands, y = _nova_pagina("RELATORIO DE ESTOQUE", "Continuacao")
            cabecalho_tabela(y)
            y -= 38

        commands.append(_hline(MARGIN, PAGE_WIDTH - MARGIN, y + 10, (0.88, 0.89, 0.90), 0.4))
        commands.append(_line(timezone.localtime(mov.data).strftime("%d/%m/%Y"), MARGIN + 8, y, 7))
        commands.append(_line(f"{mov.material.codigo} - {mov.material.nome}"[:30], MARGIN + 82, y, 7))
        commands.append(_line(mov.get_tipo_display()[:18], MARGIN + 214, y, 7))
        commands.append(_line(_qtd(mov.quantidade), MARGIN + 300, y, 7))
        commands.append(_line(_money(mov.valor_unitario or mov.material.valor_unitario), MARGIN + 350, y, 7))
        commands.append(_line(_money(mov.valor_movimentacao), MARGIN + 414, y, 7, True))
        commands.append(_line(_qtd(mov.estoque_posterior), MARGIN + 486, y, 7))
        y -= 16

    commands.append(_line("SisBastos OS", MARGIN, 22, 8, True, (0.32, 0.36, 0.40)))
    pages.append(b"".join(commands))
    return _build_pdf(pages)
