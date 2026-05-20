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
    _wrapped,
)


def _check(valor):
    return "X" if valor else " "


def gerar_ficha_producao_pdf(ordem):
    commands, y = _new_page()
    commands.append(_rect(0, PAGE_HEIGHT - 76, PAGE_WIDTH, 76, (0.96, 0.97, 0.98)))
    commands.append(_line("FICHA DE PRODUCAO", MARGIN, PAGE_HEIGHT - 36, 18, True, (0.08, 0.10, 0.12)))
    commands.append(_line(f"OS #{ordem.numero}", PAGE_WIDTH - 150, PAGE_HEIGHT - 36, 13, True, (0.08, 0.10, 0.12)))
    commands.append(_line("G2 Torneadora", MARGIN, PAGE_HEIGHT - 56, 9, False, (0.36, 0.40, 0.44)))
    y = PAGE_HEIGHT - 105

    box_w = PAGE_WIDTH - (MARGIN * 2)
    commands.append(_stroke_rect(MARGIN, y - 98, box_w, 98))
    commands.append(_line("Cliente", MARGIN + 12, y - 18, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(f"#{ordem.cliente.codigo} - {ordem.cliente.nome}"[:72], MARGIN + 86, y - 18, 9))
    commands.append(_line("Servico", MARGIN + 12, y - 36, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(ordem.titulo[:72], MARGIN + 86, y - 36, 9))
    commands.append(_line("Status", MARGIN + 12, y - 54, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(ordem.get_status_display(), MARGIN + 86, y - 54, 9))
    commands.append(_line("Prioridade", MARGIN + 260, y - 54, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(ordem.get_prioridade_display(), MARGIN + 340, y - 54, 9))
    prazo = ordem.prazo_entrega.strftime("%d/%m/%Y") if ordem.prazo_entrega else "-"
    commands.append(_line("Prazo", MARGIN + 12, y - 72, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(prazo, MARGIN + 86, y - 72, 9))
    commands.append(_line("Materiais", MARGIN + 260, y - 72, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Baixados" if ordem.materiais_baixados else "Pendentes", MARGIN + 340, y - 72, 9))
    y -= 122

    commands.append(_line("MEDIDAS E OBSERVACOES TECNICAS", MARGIN, y, 10, True, (0.08, 0.10, 0.12)))
    wrapped, y = _wrapped((ordem.medidas or "-") + "\n" + (ordem.observacoes_tecnicas or ""), MARGIN, y - 18, width=92, size=9, line_height=12)
    commands.extend(wrapped[:8])
    y -= 16

    commands.append(_line("SERVICOS", MARGIN, y, 10, True, (0.08, 0.10, 0.12)))
    y -= 16
    commands.append(_hline(MARGIN, PAGE_WIDTH - MARGIN, y))
    y -= 14
    for item in ordem.itens_servico.select_related("servico")[:8]:
        commands.append(_line((item.descricao or item.servico.nome)[:54], MARGIN, y, 9))
        commands.append(_line(f"{item.quantidade:.2f}", PAGE_WIDTH - 130, y, 9))
        y -= 14
    y -= 8

    commands.append(_line("MATERIAIS", MARGIN, y, 10, True, (0.08, 0.10, 0.12)))
    y -= 16
    commands.append(_hline(MARGIN, PAGE_WIDTH - MARGIN, y))
    y -= 14
    for item in ordem.itens_material.select_related("material")[:8]:
        commands.append(_line((item.descricao or item.material.nome)[:54], MARGIN, y, 9))
        commands.append(_line(f"{item.quantidade:.2f} {item.material.get_unidade_display()}"[:18], PAGE_WIDTH - 150, y, 9))
        y -= 14
    y -= 8

    commands.append(_line("CHECKLIST", MARGIN, y, 10, True, (0.08, 0.10, 0.12)))
    y -= 18
    checklist = [
        ("Material separado", ordem.checklist_material_separado),
        ("Peca medida", ordem.checklist_peca_medida),
        ("Servico iniciado", ordem.checklist_servico_iniciado),
        ("Conferencia final", ordem.checklist_conferencia_final),
        ("Pronto para entrega", ordem.checklist_pronto_entrega),
    ]
    for label, ok in checklist:
        commands.append(_line(f"[{_check(ok)}] {label}", MARGIN, y, 9))
        y -= 14

    if ordem.observacao_interna:
        y -= 4
        commands.append(_line("OBSERVACAO INTERNA", MARGIN, y, 10, True, (0.08, 0.10, 0.12)))
        wrapped, y = _wrapped(ordem.observacao_interna, MARGIN, y - 18, width=92, size=9, line_height=12)
        commands.extend(wrapped[:5])

    sign_y = 74
    commands.append(_hline(MARGIN + 20, MARGIN + 220, sign_y))
    commands.append(_hline(PAGE_WIDTH - MARGIN - 220, PAGE_WIDTH - MARGIN - 20, sign_y))
    commands.append(_line("Responsavel producao", MARGIN + 64, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))
    commands.append(_line("Conferencia final", PAGE_WIDTH - MARGIN - 168, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))

    return _build_pdf([b"".join(commands)])
