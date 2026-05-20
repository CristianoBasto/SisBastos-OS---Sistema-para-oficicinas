from decimal import Decimal
from pathlib import Path
from textwrap import wrap
import zlib
from django.utils import timezone


PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN = 48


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
        _line("Tecnico de servicos de tornearia", MARGIN + 238, PAGE_HEIGHT - 60, 9, False, (0.34, 0.38, 0.42)),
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

    commands.extend(_logo_header())
    y = PAGE_HEIGHT - 125

    commands.append(_rect(MARGIN, y - 28, PAGE_WIDTH - (MARGIN * 2), 36, (0.08, 0.10, 0.12)))
    commands.append(_line("ORCAMENTO DE SERVICO", MARGIN + 14, y - 12, 14, True, (1, 1, 1)))
    commands.append(_line(f"OS #{ordem.numero}", PAGE_WIDTH - 150, y - 12, 12, True, (1, 1, 1)))
    commands.append(_line(f"Gerado em {data_geracao}", PAGE_WIDTH - 150, y - 24, 7, False, (0.86, 0.88, 0.90)))
    y -= 46

    box_w = PAGE_WIDTH - (MARGIN * 2)
    box_h = 78
    box_y = y - box_h
    commands.append(_stroke_rect(MARGIN, box_y, box_w, box_h, (0.10, 0.10, 0.10), 0.8))
    left_x = MARGIN + 6
    right_x = MARGIN + 345
    cidade = ordem.cliente.cidade or "-"
    endereco = ordem.cliente.endereco or "-"
    cliente_nome = f"{ordem.cliente.codigo} - {ordem.cliente.nome}" if ordem.cliente.codigo else ordem.cliente.nome
    commands.extend(_inline_field("Cliente:", cliente_nome, left_x, y - 12, 64, width=48, size=8, max_lines=1))
    commands.extend(_inline_field("Endereco:", endereco, left_x, y - 25, 64, width=48, size=8, max_lines=1))
    commands.extend(_inline_field("Cidade:", cidade, left_x, y - 38, 64, width=48, size=8, max_lines=1))
    commands.extend(_inline_field("Email:", ordem.cliente.email or "-", left_x, y - 51, 64, width=48, size=8, max_lines=1))
    commands.extend(_inline_field("Responsavel Entr.:", ordem.cliente.responsavel or "-", left_x, y - 64, 86, width=40, size=8, max_lines=1))
    commands.extend(_inline_field("Fone:", ordem.cliente.telefone or "-", right_x, y - 12, 46, width=25, size=8, max_lines=1))
    commands.extend(_inline_field("Fax:", "-", right_x, y - 25, 46, width=25, size=8, max_lines=1))
    commands.extend(_inline_field("Celular:", "-", right_x, y - 38, 46, width=25, size=8, max_lines=1))
    commands.extend(_inline_field("RG/Insc.Est.:", "-", right_x, y - 51, 64, width=22, size=8, max_lines=1))
    commands.extend(_inline_field("CPF/CNPJ:", ordem.cliente.documento or "-", right_x, y - 64, 64, width=22, size=8, max_lines=1))
    y = box_y - 18

    itens = list(ordem.itens_servico.select_related("servico").all())
    materiais = list(ordem.itens_material.select_related("material").all())
    services_box_h = 54 + (min(len(itens), 5) * 18)
    services_box_y = y - services_box_h
    commands.extend(_section_header("SERVICOS", MARGIN, y, PAGE_WIDTH - (MARGIN * 2)))
    commands.append(_stroke_rect(MARGIN, services_box_y, PAGE_WIDTH - (MARGIN * 2), services_box_h))
    row_y = y - 38
    commands.append(_line("Servico", MARGIN + 14, row_y, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Qtd", PAGE_WIDTH - 220, row_y, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Valor unit.", PAGE_WIDTH - 170, row_y, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Subtotal", PAGE_WIDTH - 100, row_y, 9, True, (0.36, 0.40, 0.44)))
    row_y -= 10
    commands.append(_hline(MARGIN + 12, PAGE_WIDTH - MARGIN - 12, row_y))
    row_y -= 17
    if itens:
        for item in itens[:5]:
            descricao = item.descricao or item.servico.nome
            commands.append(_line(descricao[:46], MARGIN + 14, row_y, 9))
            commands.append(_line(f"{item.quantidade:.2f}", PAGE_WIDTH - 220, row_y, 9))
            commands.append(_line(_money(item.valor_unitario), PAGE_WIDTH - 170, row_y, 9))
            commands.append(_line(_money(item.subtotal), PAGE_WIDTH - 100, row_y, 9, True))
            row_y -= 18
    else:
        commands.append(_line(ordem.servico.nome[:46], MARGIN + 14, row_y, 9))
        commands.append(_line("1,00", PAGE_WIDTH - 220, row_y, 9))
        commands.append(_line(_money(ordem.servico.valor_base), PAGE_WIDTH - 170, row_y, 9))
        commands.append(_line(_money(ordem.servico.valor_base), PAGE_WIDTH - 100, row_y, 9, True))
    y = services_box_y - 24

    materials_box_h = 54 + (min(len(materiais), 5) * 18)
    materials_box_y = y - materials_box_h
    commands.extend(_section_header("MATERIAIS", MARGIN, y, PAGE_WIDTH - (MARGIN * 2)))
    commands.append(_stroke_rect(MARGIN, materials_box_y, PAGE_WIDTH - (MARGIN * 2), materials_box_h))
    row_y = y - 38
    commands.append(_line("Material", MARGIN + 14, row_y, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Qtd", PAGE_WIDTH - 220, row_y, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Valor unit.", PAGE_WIDTH - 170, row_y, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Subtotal", PAGE_WIDTH - 100, row_y, 9, True, (0.36, 0.40, 0.44)))
    row_y -= 10
    commands.append(_hline(MARGIN + 12, PAGE_WIDTH - MARGIN - 12, row_y))
    row_y -= 17
    if materiais:
        for item in materiais[:5]:
            descricao = item.descricao or item.material.nome
            commands.append(_line(descricao[:46], MARGIN + 14, row_y, 9))
            commands.append(_line(f"{item.quantidade:.2f} {item.material.get_unidade_display()}"[:16], PAGE_WIDTH - 220, row_y, 9))
            commands.append(_line(_money(item.valor_unitario), PAGE_WIDTH - 170, row_y, 9))
            commands.append(_line(_money(item.subtotal), PAGE_WIDTH - 100, row_y, 9, True))
            row_y -= 18
    else:
        commands.append(_line("Sem materiais informados", MARGIN + 14, row_y, 9, False, (0.42, 0.46, 0.50)))
    y = materials_box_y - 24

    valor_servicos = ordem.valor_servicos_total + ordem.custo_terceiros
    valor_materiais = ordem.valor_materiais_total

    rows = [
        ("Servicos", valor_servicos),
        ("Materiais", valor_materiais),
        ("Desconto", ordem.desconto),
    ]

    fin_box_h = 214 if ordem.forma_pagamento_orcamento in ["CARTAO", "BOLETO"] else 190
    fin_box_y = y - fin_box_h
    commands.extend(_section_header("RESUMO DO ORCAMENTO", MARGIN, y, PAGE_WIDTH - (MARGIN * 2)))
    commands.append(_stroke_rect(MARGIN, fin_box_y, PAGE_WIDTH - (MARGIN * 2), fin_box_h))
    row_y = y - 38
    commands.append(_line("Descricao", MARGIN + 14, row_y, 9, True, (0.36, 0.40, 0.44)))
    commands.append(_line("Valor", PAGE_WIDTH - 150, row_y, 9, True, (0.36, 0.40, 0.44)))
    row_y -= 10
    commands.append(_hline(MARGIN + 12, PAGE_WIDTH - MARGIN - 12, row_y))
    row_y -= 17
    for label, value in rows:
        prefix = "- " if "Desconto" in label else ""
        commands.append(_line(label, MARGIN + 14, row_y, 10))
        commands.append(_line(f"{prefix}{_money(value)}", PAGE_WIDTH - 170, row_y, 10, True))
        row_y -= 18

    row_y -= 2
    commands.append(_rect(MARGIN + 12, row_y - 18, PAGE_WIDTH - (MARGIN * 2) - 24, 30, (0.08, 0.10, 0.12)))
    commands.append(_line("TOTAL", MARGIN + 24, row_y - 7, 13, True, (1, 1, 1)))
    commands.append(_line(_money(ordem.valor_total), PAGE_WIDTH - 176, row_y - 7, 14, True, (1, 1, 1)))
    row_y -= 40

    commands.append(_line("Forma de pagamento", MARGIN + 14, row_y, 10, True, (0.36, 0.40, 0.44)))
    forma_pagamento = ordem.get_forma_pagamento_orcamento_display()
    wrapped, unused_y = _wrapped(forma_pagamento, MARGIN + 170, row_y, width=50, size=10, line_height=12)
    commands.extend(wrapped[:2])
    if ordem.forma_pagamento_orcamento in ["CARTAO", "BOLETO"]:
        row_y -= 22
        commands.append(_line("Parcelamento", MARGIN + 14, row_y, 10, True, (0.36, 0.40, 0.44)))
        commands.append(
            _line(
                f"{ordem.parcelas_orcamento}x de {_money(ordem.valor_parcela_orcamento)}",
                MARGIN + 170,
                row_y,
                10,
            )
        )
    y = fin_box_y - 18

    if y - 84 < 58:
        pages.append(b"".join(commands))
        commands, y = _new_page()

    cond_box_h = 84
    cond_box_y = y - cond_box_h
    commands.extend(_section_header("CONDICOES E APROVACAO", MARGIN, y, PAGE_WIDTH - (MARGIN * 2)))
    commands.append(_stroke_rect(MARGIN, cond_box_y, PAGE_WIDTH - (MARGIN * 2), cond_box_h))
    wrapped, unused_y = _wrapped(
        "Orcamento sujeito a confirmacao apos analise final da peca, disponibilidade de material e aprovacao do cliente.",
        MARGIN + 14,
        y - 36,
        width=82,
        size=9,
        line_height=12,
    )
    commands.extend(wrapped)
    sign_y = cond_box_y + 28
    commands.append(_hline(MARGIN + 38, MARGIN + 210, sign_y))
    commands.append(_hline(PAGE_WIDTH - MARGIN - 210, PAGE_WIDTH - MARGIN - 38, sign_y))
    commands.append(_line("Responsavel G2", MARGIN + 76, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))
    commands.append(_line("Aprovacao do cliente", PAGE_WIDTH - MARGIN - 178, sign_y - 14, 8, False, (0.42, 0.46, 0.50)))

    commands.append(_line("G2 Torneadora", MARGIN, 18, 8, True, (0.32, 0.36, 0.40)))
    commands.append(_line(f"Orcamento OS #{ordem.numero} - {data_geracao}", PAGE_WIDTH - 190, 18, 8, False, (0.32, 0.36, 0.40)))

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


def _build_pdf(page_streams):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]

    xobject_resource = b""
    logo_path = Path(__file__).resolve().parent.parent / "static" / "vendas" / "logo_tornearia.png"
    if logo_path.exists():
        logo = _decode_png(logo_path)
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
