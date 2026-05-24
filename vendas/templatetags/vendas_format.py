from decimal import Decimal, InvalidOperation

from django import template


register = template.Library()


@register.filter
def moeda(value):
    try:
        numero = Decimal(str(value or 0))
    except (InvalidOperation, ValueError, TypeError):
        numero = Decimal("0")
    texto = f"{numero:,.2f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")
