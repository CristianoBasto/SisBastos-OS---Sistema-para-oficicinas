from decimal import Decimal
from pathlib import Path
from textwrap import wrap
import zlib
from django.utils import timezone


PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN = 48

# Cache do logo PNG processado — decodificado uma única vez por processo
_LOGO_CACHE = None
_LOGO_PATH_CACHE = None


def _money(value):
    value = value or Decimal("0")
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pdf_text(value):
    text = str(value or "")
    return (
        text.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .encode("cp1252", errors="replace")
    )


def _line(text, x, y, size=10, bold=False, color=(0, 0, 0)):
    font = "/F2" if bold else "/F1"
    color_cmd = f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg ".encode("ascii")
    return b"%sBT %s %d Tf %d %d Td (%s) Tj ET\n" % (
        color_cmd,
        font.encode("ascii"),
        size,
        x,
        y,
        _pdf_text(text),
    )


def _rule(y):
    return f"{MARGIN} {y} m {PAGE_WIDTH - MARGIN} {y} l S\n".encode("ascii")


def _rect(x, y, width, height, color):
    return (
        f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
        f"{x} {y} {width} {height} re f\n"
    ).encode("ascii")


def _stroke_rect(x, y, width, height, color=(0.82, 0.84, 0.86), line_width=0.8):
    return (
        f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG "
        f"{line_width:.2f} w {x} {y} {width} {height} re S\n"
    ).encode("ascii")


def _hline(x1, x2, y, color=(0.82, 0.84, 0.86), line_width=0.6):
    return (
        f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG "
        f"{line_width:.2f} w {x1} {y} m {x2} {y} l S\n"
    ).encode("ascii")


def _section_header(title, x, y, width):
    return [
        _rect(x, y - 18, width, 24, (0.96, 0.97, 0.98)),
        _stroke_rect(x, y - 18, width, 24),
        _line(title, x + 10, y - 10, 10, True, (0.12, 0.16, 0.20)),
    ]


def _field(label, value, x, y, label_width=78, size=9):
    return [
        _line(label, x, y, size, True, (0.36, 0.40, 0.44)),
        _line(value or "-", x + label_width, y, size, False, (0.08, 0.10, 0.12)),
    ]


def _wrapped_field(label, value, x, y, label_width=78, width=28, size=9, line_height=11, max_lines=2):
    commands = [_line(label, x, y, size, True, (0.36, 0.40, 0.44))]
    lines = []
    for paragraph in str(value or "-").splitlines() or ["-"]:
        lines.extend(wrap(paragraph, width=width) or [""])
    for index, line in enumerate(lines[:max_lines]):
        commands.append(_line(line, x + label_width, y - (index * line_height), size, False, (0.08, 0.10, 0.12)))
    return commands


def _inline_field(label, value, x, y, label_width=64, width=40, size=8, max_lines=1):
    commands = [_line(label, x, y, size, False, (0, 0, 0))]
    lines = []
    for paragraph in str(value or "-").splitlines() or ["-"]:
        lines.extend(wrap(paragraph, width=width) or [""])
    for index, line in enumerate(lines[:max_lines]):
        commands.append(_line(line, x + label_width, y - (index * 11), size, False, (0, 0, 0)))
    return commands


def _circle(cx, cy, radius, color):
    kappa = 0.5522847498
    c = radius * kappa
    return (
        f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
        f"{cx + radius:.2f} {cy:.2f} m "
        f"{cx + radius:.2f} {cy + c:.2f} {cx + c:.2f} {cy + radius:.2f} {cx:.2f} {cy + radius:.2f} c "
        f"{cx - c:.2f} {cy + radius:.2f} {cx - radius:.2f} {cy + c:.2f} {cx - radius:.2f} {cy:.2f} c "
        f"{cx - radius:.2f} {cy - c:.2f} {cx - c:.2f} {cy - radius:.2f} {cx:.2f} {cy - radius:.2f} c "
        f"{cx + c:.2f} {cy - radius:.2f} {cx + radius:.2f} {cy - c:.2f} {cx + radius:.2f} {cy:.2f} c f\n"
    ).encode("ascii")


def _logo_header():
    commands = [
        _rect(0, PAGE_HEIGHT - 108, PAGE_WIDTH, 108, (0.98, 0.985, 0.99)),
        b"q 172 0 0 78 48 754 cm /ImLogo Do Q\n",
        _line("ORCAMENTO", MARGIN + 238, PAGE_HEIGHT - 42, 18, True, (0.10, 0.13, 0.16)),
        _line("Tecnico de ordens de servico", MARGIN + 238, PAGE_HEIGHT - 60, 9, False, (0.34, 0.38, 0.42)),
        _line("Documento para aprovacao do cliente", MARGIN + 238, PAGE_HEIGHT - 75, 8, False, (0.46, 0.50, 0.54)),
        _rect(MARGIN + 238, PAGE_HEIGHT - 86, 166, 3, (0.88, 0.12, 0.16)),
        _line("Av. Cleriston Andrade, 1234 - Centro", MARGIN + 238, PAGE_HEIGHT - 98, 7, False, (0.32, 0.36, 0.40)),
        _line("Barreiras - BA | CNPJ 00.000.000/0000-00 | Tel. (77) 3612-7408", MARGIN + 238, PAGE_HEIGHT - 108, 7, False, (0.32, 0.36, 0.40)),
    ]
    return commands


def _wrapped(content, x, y, width=92, size=10, line_height=14):
    commands = []
    for paragraph in str(content or "-").splitlines() or ["-"]:
        for line in wrap(paragraph, width=width) or [""]:
            commands.append(_line(line, x, y, size=size))
            y -= line_height
    return commands, y


def _new_page():
    return [], PAGE_HEIGHT - MARGIN


def _ensure_space(pages, commands, y, needed=70):
    if y < MARGIN + needed:
        pages.append(b"".join(commands))
        return _new_page()
    return commands, y


def gerar_orcamento_pdf(ordem):
    pages = []
    commands, y = _new_page()
    data_geracao = timezone.localdate().strftime("%d/%m/%Y")

    box_w = PAGE_WIDTH - (MARGIN * 2)
    cliente_nome = f"{ordem.cliente.codigo} - {ordem.cliente.nome}" if ordem.cliente.codigo else ordem.cliente.nome
    veiculo = ordem.veiculo

    commands.append(_stroke_rect(MARGIN, PAGE_HEIGHT - 118, 205, 78, (0.08, 0.10, 0.12), 0.9))
    commands.append(b"q 100 0 0 44 56 741 cm /ImLogo Do Q\n")
    commands.append(_line("SisBastos OS", MARGIN + 12, PAGE_HEIGHT - 102, 8, True, (0.10, 0.13, 0.16)))
    commands.append(_line("Sistema de Ordens de Servico", MARGIN + 12, PAGE_HEIGHT - 113, 7, False, (0.34, 0.38, 0.42)))

    commands.append(_stroke_rect(MARGIN + 212, PAGE_HEIGHT - 118, box_w - 212, 78, (0.08, 0.10, 0.12), 0.9))
    commands.append(_line("ORCAMENTO / ORDEM DE SERVICO", MARGIN + 224, PAGE_HEIGHT - 52, 12, True, (0.08, 0.10, 0.12)))
    commands.append(_line(f"No {ordem.numero}", MARGIN + 224, PAGE_HEIGHT - 67, 9, True, (0.28, 0.32, 0.36)))
    commands.append(_line("Empresa: SisBastos OS", MARGIN + 224, PAGE_HEIGHT - 80, 8))
    commands.append(_line("Endereco: Av. Cleriston Andrade, 1234 - Centro - Barreiras/BA", MARGIN + 224, PAGE_HEIGHT - 92, 7))
    commands.append(_line("CNPJ: 00.000.000/0000-00   Fone: (77) 3612-7408", MARGIN + 224, PAGE_HEIGHT - 104, 7))
    commands.append(_line(f"Data: {data_geracao}", MARGIN + 224, PAGE_HEIGHT - 115, 7))

    y = PAGE_HEIGHT - 132
    commands.append(_stroke_rect(MARGIN, y - 78, box_w, 78, (0.08, 0.10, 0.12), 0.8))
    left_x = MARGIN + 8
    right_x = MARGIN + 322
    commands.extend(_inline_field("Cliente:", cliente_nome, left_x, y - 14, 58, width=54, size=7, max_lines=1))
    commands.extend(_inline_field("End.:", ordem.cliente.endereco or "-", left_x, y - 27, 58, width=54, size=7, max_lines=1))
    commands.extend(_inline_field("Cidade:", ordem.cliente.cidade or "-", left_x, y - 40, 58, width=42, size=7, max_lines=1))
    commands.extend(_inline_field("Email:", ordem.cliente.email or "-", left_x, y - 53, 58, width=52, size=7, max_lines=1))
    commands.extend(_inline_field("Resp.:", ordem.cliente.responsavel or "-", left_x, y - 66, 58, width=52, size=7, max_lines=1))
    commands.extend(_inline_field("Fone:", ordem.cliente.telefone or "-", right_x, y - 14, 54, width=28, size=7, max_lines=1))
    commands.extend(_inline_field("CPF/CNPJ:", ordem.cliente.documento or "-", right_x, y - 27, 54, width=28, size=7, max_lines=1))
    commands.extend(_inline_field("Entrada:", ordem.data_abertura.strftime("%d/%m/%Y"), right_x, y - 40, 54, width=28, size=7, max_lines=1))
    commands.extend(_inline_field("Previsao:", ordem.prazo_entrega.strftime("%d/%m/%Y") if ordem.prazo_entrega else "-", right_x, y - 53, 54, width=28, size=7, max_lines=1))
    y -= 88

    commands.append(_rect(MARGIN, y - 16, box_w, 18, (0.93, 0.95, 0.97)))
    commands.append(_stroke_rect(MARGIN, y - 16, box_w, 18, (0.08, 0.10, 0.12), 0.7))
    commands.append(_line("* * *  DADOS DO VEICULO  * * *", MARGIN + 164, y - 10, 9, True, (0.08, 0.10, 0.12)))
    y -= 24
    commands.append(_stroke_rect(MARGIN, y - 50, box_w, 50, (0.08, 0.10, 0.12), 0.8))
    if veiculo:
        modelo = f"{veiculo.marca or '-'} {veiculo.modelo}".strip()
        commands.extend(_inline_field("Veiculo:", modelo, left_x, y - 12, 58, width=54, size=7, max_lines=1))
        commands.extend(_inline_field("Placa:", veiculo.placa, right_x, y - 12, 54, width=26, size=7, max_lines=1))
        commands.extend(_inline_field("Km:", ordem.km_entrada or veiculo.quilometragem or "-", left_x, y - 25, 58, width=24, size=7, max_lines=1))
        commands.extend(_inline_field("Cor:", veiculo.cor or "-", MARGIN + 170, y - 25, 40, width=22, size=7, max_lines=1))
        commands.extend(_inline_field("Ano:", veiculo.ano or "-", right_x, y - 25, 54, width=20, size=7, max_lines=1))
        commands.extend(_inline_field("Chassi:", veiculo.chassi or "-", left_x, y - 38, 58, width=72, size=7, max_lines=1))
    else:
        commands.append(_line("Veiculo nao informado", left_x, y - 22, 8))
    y -= 60

    commands.append(_stroke_rect(MARGIN, y - 46, box_w, 46, (0.08, 0.10, 0.12), 0.8))
    commands.extend(_inline_field("Problema:", ordem.titulo, left_x, y - 13, 64, width=86, size=7, max_lines=1))
    commands.extend(_inline_field("Diagnostico:", ordem.diagnostico or "-", left_x, y - 26, 64, width=86, size=7, max_lines=1))
    commands.extend(_inline_field("Obs.:", "Orcamento sujeito a aprovacao do cliente.", left_x, y - 39, 64, width=86, size=7, max_lines=1))
    y -= 58

    itens = list(ordem.itens_servico.select_related("servico").all())
    materiais = list(ordem.itens_material.select_related("material").all())

    def tabela(cabecalho, linhas, y_atual, total_label, total_valor):
        row_h = 13
        max_rows = 11 if cabecalho == "CODIGO  DESCRICAO DO PRODUTO" else 8
        linhas_exibidas = linhas[:max_rows]
        h = 28 + (len(linhas_exibidas) * row_h) + 18
        commands.append(_stroke_rect(MARGIN, y_atual - h, box_w, h, (0.08, 0.10, 0.12), 0.8))
        commands.append(_rect(MARGIN, y_atual - 16, box_w, 17, (0.93, 0.95, 0.97)))
        commands.append(_line(cabecalho, MARGIN + 8, y_atual - 10, 7, True, (0.08, 0.10, 0.12)))
        commands.append(_line("QTD", PAGE_WIDTH - 210, y_atual - 10, 7, True, (0.08, 0.10, 0.12)))
        commands.append(_line("VL UNIT", PAGE_WIDTH - 160, y_atual - 10, 7, True, (0.08, 0.10, 0.12)))
        commands.append(_line("VL TOTAL", PAGE_WIDTH - 96, y_atual - 10, 7, True, (0.08, 0.10, 0.12)))
        linha_y = y_atual - 28
        if linhas_exibidas:
            for codigo, descricao, qtd, valor_unit, subtotal in linhas_exibidas:
                commands.append(_line(str(codigo)[:8], MARGIN + 8, linha_y, 7))
                commands.append(_line(str(descricao)[:52], MARGIN + 58, linha_y, 7))
                commands.append(_line(qtd, PAGE_WIDTH - 210, linha_y, 7))
                commands.append(_line(_money(valor_unit).replace("R$ ", ""), PAGE_WIDTH - 160, linha_y, 7))
                commands.append(_line(_money(subtotal).replace("R$ ", ""), PAGE_WIDTH - 96, linha_y, 7, True))
                linha_y -= row_h
        else:
            commands.append(_line("Nenhum item informado", MARGIN + 8, linha_y, 7, False, (0.42, 0.46, 0.50)))
            linha_y -= row_h
        if len(linhas) > len(linhas_exibidas):
            commands.append(_line(f"+ {len(linhas) - len(linhas_exibidas)} item(ns) no sistema", MARGIN + 58, linha_y, 7, False, (0.42, 0.46, 0.50)))
        commands.append(_hline(MARGIN + 8, PAGE_WIDTH - MARGIN - 8, y_atual - h + 18, (0.08, 0.10, 0.12), 0.5))
        commands.append(_line(total_label, PAGE_WIDTH - 210, y_atual - h + 6, 8, True))
        commands.append(_line(_money(total_valor).replace("R$ ", ""), PAGE_WIDTH - 96, y_atual - h + 6, 8, True))
        return y_atual - h - 10

    linhas_servicos = [
        (item.servico.codigo, item.descricao or item.servico.nome, f"{item.quantidade:.2f}", item.valor_unitario, item.subtotal)
        for item in itens
    ]
    if not linhas_servicos:
        linhas_servicos = [(ordem.servico.codigo, ordem.servico.nome, "1,00", ordem.servico.valor_base, ordem.servico.valor_base)]
    linhas_materiais = [
        (item.material.codigo, item.descricao or item.material.nome, f"{item.quantidade:.2f}", item.valor_unitario, item.subtotal)
        for item in materiais
    ]

    valor_servicos = ordem.valor_servicos_total + ordem.custo_terceiros
    valor_materiais = ordem.valor_materiais_total
    y = tabela("CODIGO  DESCRICAO DO SERVICO", linhas_servicos, y, "TOTAL SERVICOS..:", valor_servicos)
    y = tabela("CODIGO  DESCRICAO DO PRODUTO", linhas_materiais, y, "TOTAL PRODUTOS..:", valor_materiais)

    totals_h = 88
    commands.append(_stroke_rect(MARGIN, y - totals_h, box_w, totals_h, (0.08, 0.10, 0.12), 0.8))
    commands.append(_line("DESCONTO SERVICOS:", MARGIN + 8, y - 14, 8))
    commands.append(_line("DESCONTO PRODUTOS:", MARGIN + 8, y - 28, 8))
    commands.append(_line("DESCONTO GERAL:", MARGIN + 8, y - 42, 8))
    commands.append(_line(_money(ordem.desconto).replace("R$ ", ""), MARGIN + 124, y - 42, 8, True))
    commands.append(_line("FORMA PAGAMENTO:", MARGIN + 250, y - 14, 8, True))
    commands.append(_line(ordem.get_forma_pagamento_orcamento_display()[:28], MARGIN + 360, y - 14, 8))
    if ordem.forma_pagamento_orcamento in ["CARTAO", "BOLETO"]:
        commands.append(_line("PARCELAS:", MARGIN + 250, y - 28, 8, True))
        commands.append(_line(f"{ordem.parcelas_orcamento}x de {_money(ordem.valor_parcela_orcamento)}", MARGIN + 360, y - 28, 8))
    commands.append(_rect(MARGIN + 246, y - 72, box_w - 254, 24, (0.08, 0.10, 0.12)))
    commands.append(_line("TOTAL A PAGAR....:", MARGIN + 258, y - 57, 10, True, (1, 1, 1)))
    commands.append(_line(_money(ordem.valor_total), PAGE_WIDTH - 150, y - 57, 11, True, (1, 1, 1)))
    y -= totals_h + 12

    commands.append(_line("O TOTAL PODERA SOFRER ALTERACAO CASO HAJA INCLUSAO/EXCLUSAO DE ITENS MEDIANTE AUTORIZACAO.", MARGIN, y, 7, True))
    y -= 24
    commands.append(_line("BARREIRAS,  ___/___/______", MARGIN, y, 8))
    commands.append(_hline(PAGE_WIDTH - 250, PAGE_WIDTH - MARGIN, y + 1, (0.08, 0.10, 0.12), 0.7))
    commands.append(_line("ASSINATURA DO CLIENTE", PAGE_WIDTH - 210, y - 12, 7, False, (0.42, 0.46, 0.50)))
    commands.append(_line(f"Orcamento gerado em {data_geracao}", MARGIN, 18, 7, False, (0.32, 0.36, 0.40)))

    pages.append(b"".join(commands))
    return _build_pdf(pages)


def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Arquivo de logo nao e um PNG valido.")

    pos = 8
    width = height = bit_depth = color_type = None
    idat = bytearray()
    while pos < len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        chunk_type = data[pos + 4:pos + 8]
        chunk_data = data[pos + 8:pos + 8 + length]
        pos += length + 12
        if chunk_type == b"IHDR":
            width = int.from_bytes(chunk_data[0:4], "big")
            height = int.from_bytes(chunk_data[4:8], "big")
            bit_depth = chunk_data[8]
            color_type = chunk_data[9]
        elif chunk_type == b"IDAT":
            idat.extend(chunk_data)
        elif chunk_type == b"IEND":
            break

    if bit_depth != 8 or color_type not in (2, 6):
        raise ValueError("O logo PNG precisa ser RGB ou RGBA com 8 bits.")

    channels = 4 if color_type == 6 else 3
    stride = width * channels
    raw = zlib.decompress(bytes(idat))
    rows = []
    cursor = 0
    previous = bytearray(stride)

    for _ in range(height):
        filter_type = raw[cursor]
        cursor += 1
        scanline = bytearray(raw[cursor:cursor + stride])
        cursor += stride
        for i in range(stride):
            left = scanline[i - channels] if i >= channels else 0
            up = previous[i]
            upper_left = previous[i - channels] if i >= channels else 0
            if filter_type == 1:
                scanline[i] = (scanline[i] + left) & 0xFF
            elif filter_type == 2:
                scanline[i] = (scanline[i] + up) & 0xFF
            elif filter_type == 3:
                scanline[i] = (scanline[i] + ((left + up) // 2)) & 0xFF
            elif filter_type == 4:
                scanline[i] = (scanline[i] + _paeth(left, up, upper_left)) & 0xFF
            elif filter_type != 0:
                raise ValueError("Filtro PNG nao suportado.")
        rows.append(scanline)
        previous = scanline

    rgb = bytearray()
    alpha = bytearray()
    for row in rows:
        for i in range(0, len(row), channels):
            rgb.extend(row[i:i + 3])
            if channels == 4:
                alpha.append(row[i + 3])

    return {
        "width": width,
        "height": height,
        "rgb": zlib.compress(bytes(rgb)),
        "alpha": zlib.compress(bytes(alpha)) if alpha else None,
    }


def _get_logo_cached():
    """Decodifica o logo PNG uma única vez e mantém em cache de memória.
    Evita o custo de reprocessar pixel a pixel a cada PDF gerado.
    """
    global _LOGO_CACHE, _LOGO_PATH_CACHE
    logo_path = Path(__file__).resolve().parent.parent / "static" / "vendas" / "logo_sisbastos.png"
    if not logo_path.exists():
        return None
    path_str = str(logo_path)
    if _LOGO_CACHE is None or _LOGO_PATH_CACHE != path_str:
        _LOGO_CACHE = _decode_png(logo_path)
        _LOGO_PATH_CACHE = path_str
    return _LOGO_CACHE


def _build_pdf(page_streams):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]

    xobject_resource = b""
    logo_path = Path(__file__).resolve().parent.parent / "static" / "vendas" / "logo_sisbastos.png"
    logo = _get_logo_cached() if logo_path.exists() else None
    if logo is not None:
        alpha_number = None
        if logo["alpha"]:
            alpha_number = len(objects) + 1
            objects.append(
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\n"
                b"stream\n%s\nendstream"
                % (logo["width"], logo["height"], len(logo["alpha"]), logo["alpha"])
            )

        image_number = len(objects) + 1
        smask = f" /SMask {alpha_number} 0 R".encode("ascii") if alpha_number else b""
        objects.append(
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
            b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode%s /Length %d >>\n"
            b"stream\n%s\nendstream"
            % (logo["width"], logo["height"], smask, len(logo["rgb"]), logo["rgb"])
        )
        xobject_resource = b"/XObject << /ImLogo %d 0 R >>" % image_number

    page_object_numbers = []
    for stream in page_streams:
        content_number = len(objects) + 1
        page_number = len(objects) + 2
        objects.append(
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)
        )
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
            b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> %s >> /Contents %d 0 R >>"
            % (PAGE_WIDTH, PAGE_HEIGHT, xobject_resource, content_number)
        )
        page_object_numbers.append(page_number)

    kids = b" ".join(f"{number} 0 R".encode("ascii") for number in page_object_numbers)
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_object_numbers))

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode("ascii"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)