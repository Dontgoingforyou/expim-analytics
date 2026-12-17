from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.errors import ValidationError
from app.models import Figures


def figures(revenue: int, cogs: int, expenses: int) -> Figures:
    profit = revenue - cogs - expenses
    margin = None if revenue == 0 else Decimal(profit) / Decimal(revenue)
    return Figures(revenue, cogs, expenses, profit, margin)


def format_rubles(kopecks: int) -> str:
    sign = "−" if kopecks < 0 else ""
    rubles, cents = divmod(abs(kopecks), 100)
    grouped = f"{rubles:,}".replace(",", " ")
    if cents:
        return f"{sign}{grouped},{cents:02d} ₽"
    return f"{sign}{grouped} ₽"


def format_margin(margin: Decimal | None) -> str:
    if margin is None:
        return "—"
    percent = (margin * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = f"{percent:.2f}".replace(".", ",")
    return f"{text} %"


def rubles_to_kopecks(raw: str) -> int:
    text = raw.strip().replace(" ", "").replace("₽", "").replace(",", ".")
    if not text:
        raise ValidationError("Укажите цену")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValidationError("Цена должна быть числом") from exc
    kopecks = value * 100
    if kopecks != kopecks.to_integral_value():
        raise ValidationError("Цена задаётся с точностью до копейки")
    amount = int(kopecks)
    if amount < 0:
        raise ValidationError("Цена не может быть отрицательной")
    return amount
