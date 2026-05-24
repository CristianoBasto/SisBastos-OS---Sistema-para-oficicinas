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
    commands.append(_line("FICHA DE EXECUCAO", MARGIN, PAGE_HEIGHT - 36, 18, True, (0.08, 0.10, 0.12)))
    commands.append(_line(f"OS #{ordem.numero}", PAGE_WIDTH - 150, PAGE_HEIGHT - 36, 13, True, (0.08, 0.10, 0.12)))
    commands.append(_line("SisBastos OS", MARGIN, PAGE_HEIGHT - 56, 9, False, (0.36, 0.40, 0.44)))
    y = PAGE_HEIGHT - 105

    box_w = PAGE_WIDTH - (MARGIN * 2)
    commands.append(_stroke_rect(MARGIN, y - 122, box_w, 122))
    commands.append(_line("Cliente", MARGIN + 12, y - 18, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(f"#{ordem.cliente.codigo} - {ordem.cliente.nome}"[:72], MARGIN + 86, y - 18, 9))
    if ordem.veiculo:
        veiculo = ordem.veiculo
        veiculo_texto = f"{veiculo.placa} - {veiculo.marca or '-'} {veiculo.modelo}"[:72]
    else:
        veiculo_texto = "-"
    commands.append(_line("Veiculo", MARGIN + 12, y - 36, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(veiculo_texto, MARGIN + 86, y - 36, 9))
    commands.append(_line("Km entrada", MARGIN + 380, y - 36, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(str(ordem.km_entrada or "-"), MARGIN + 460, y - 36, 9))
    commands.append(_line("Servico", MARGIN + 12, y - 54, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(ordem.titulo[:72], MARGIN + 86, y - 54, 9))
    commands.append(_line("Status", MARGIN + 12, y - 72, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(ordem.get_status_display(), MARGIN + 86, y - 72, 9))
    commands.append(_line("Prioridade", MARGIN + 260, y - 72, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(ordem.get_prioridade_display(), MARGIN + 340, y - 72, 9))
    prazo = ordem.prazo_entrega.strftime("%d/%m/%Y") if ordem.prazo_entrega else "-"
    commands.append(_line("Prazo", MARGIN + 12, y - 90, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line(prazo, MARGIN + 86, y - 90, 9))
    commands.append(_line("Materiais/Pecas", MARGIN + 260, y - 90, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Baixados" if ordem.materiais_baixados else "Pendentes", MARGIN + 340, y - 90, 9))
    commands.append(_line("Diagnostico", MARGIN + 12, y - 108, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line((ordem.diagnostico or "-")[:76], MARGIN + 86, y - 108, 9))
    y -= 146

    commands.append(_line("DIAGNOSTICO", MARGIN, y, 10, True, (0.08, 0.10, 0.12)))
    wrapped, y = _wrapped(ordem.diagnostico or "-", MARGIN, y - 18, width=92, size=9, line_height=12)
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

    commands.append(_line("MATERIAIS/PECAS", MARGIN, y, 10, True, (0.08, 0.10, 0.12)))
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
        ("Material/peca separado", ordem.checklist_material_separado),
        ("Peca medida", ordem.checklist_peca_medida),
        ("Servico iniciado", ordem.checklist_servico_iniciado),
        ("Conferencia final", ordem.checklist_conferencia_final),
        ("Pronto para entrega", ordem.checklist_pronto_entrega),
        ("Oleo", ordem.checklist_oleo),
        ("Pneus", ordem.checklist_pneus),
        ("Freios", ordem.checklist_freios),
        ("Suspensao", ordem.checklist_suspensao),
        ("Bateria", ordem.checklist_bateria),
        ("Luzes", ordem.checklist_luzes),
        ("Arrefecimento", ordem.checklist_arrefecimento),
        ("Entrada/saida", ordem.checklist_entrada_saida),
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
    commands.append(_line("Responsavel execucao", MARGIN + 64, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))
    commands.append(_line("Conferencia final", PAGE_WIDTH - MARGIN - 168, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))

    return _build_pdf([b"".join(commands)])
