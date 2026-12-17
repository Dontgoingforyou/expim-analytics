from datetime import datetime

from app.errors import ConflictError, ValidationError
from app.models import (
    Allocation,
    AllocationResult,
    GoodsReturn,
    Layer,
    Report,
    Restoration,
    Sale,
    SaleFigures,
    StockLine,
)
from app.money import figures


def allocate(
    layers: tuple[Layer, ...] | list[Layer],
    sales: tuple[Sale, ...] | list[Sale],
    returns: tuple[GoodsReturn, ...] | list[GoodsReturn] = (),
) -> AllocationResult:
    for layer in layers:
        check_layer(layer)
    for sale in sales:
        check_sale(sale)
    for item in returns:
        check_return(item)

    remaining = {layer.layer_id: layer.qty for layer in layers}
    ordered = sorted(layers, key=lambda layer: (layer.occurred_on, layer.seq, layer.layer_id))
    allocations: list[Allocation] = []
    restorations: list[Restoration] = []
    # Последние списанные единицы продажи возвращаются первыми,
    # поэтому полный возврат восстанавливает те же слои.
    open_lots: dict[int, list[list[int]]] = {}

    events: list[tuple[str, int, int, Sale | GoodsReturn]] = []
    events.extend((sale.occurred_on, sale.seq, 0, sale) for sale in sales)
    events.extend((item.occurred_on, item.seq, 1, item) for item in returns)
    for _day, _seq, _kind, document in sorted(events, key=lambda event: event[:3]):
        if isinstance(document, Sale):
            _consume(document, ordered, remaining, allocations, open_lots)
            continue
        _restore(document, remaining, open_lots, restorations)
    return AllocationResult(tuple(allocations), tuple(restorations))


def build_report(
    layers: tuple[Layer, ...] | list[Layer],
    sales: tuple[Sale, ...] | list[Sale],
    date_from: str,
    date_to: str,
    returns: tuple[GoodsReturn, ...] | list[GoodsReturn] = (),
) -> Report:
    check_period(date_from, date_to)
    for layer in layers:
        check_layer(layer)
    for sale in sales:
        check_sale(sale)
    for item in returns:
        check_return(item)

    active_layers = tuple(layer for layer in layers if layer.occurred_on <= date_to)
    # Продажи до начала периода всё равно съедают слои.
    active_sales = tuple(sale for sale in sales if sale.occurred_on <= date_to)
    active_returns = tuple(item for item in returns if item.occurred_on <= date_to)
    result = allocate(active_layers, active_sales, active_returns)
    visible = tuple(sale for sale in active_sales if sale.occurred_on >= date_from)
    returned_qty = _qty_by_sale(active_returns)
    cogs_by_sale = _amount_by_sale(result.allocations)
    restored_by_sale = _amount_by_sale(result.restorations)
    sale_rows = _sale_rows(visible, returned_qty, cogs_by_sale, restored_by_sale)
    stock = _stock(active_layers, result)
    totals = figures(
        sum(row.figures.revenue for row in sale_rows),
        sum(row.figures.cogs for row in sale_rows),
        sum(row.figures.expenses for row in sale_rows),
    )
    return Report(totals, tuple(sale_rows), stock, sum(line.amount for line in stock))


def _consume(
    sale: Sale,
    ordered: list[Layer],
    remaining: dict[int, int],
    allocations: list[Allocation],
    open_lots: dict[int, list[list[int]]],
) -> None:
    need = sale.qty
    for layer in ordered:
        if layer.product_id != sale.product_id or remaining[layer.layer_id] <= 0:
            continue
        if not _is_available(layer, sale.occurred_on, sale.seq):
            continue
        take = min(need, remaining[layer.layer_id])
        remaining[layer.layer_id] -= take
        need -= take
        allocations.append(Allocation(sale.sale_id, layer.layer_id, take, take * layer.unit_cost))
        open_lots.setdefault(sale.sale_id, []).append([layer.layer_id, take, layer.unit_cost])
        if need == 0:
            return
    raise ConflictError("Недостаточно остатка, продажа не проведена")


def _restore(
    item: GoodsReturn,
    remaining: dict[int, int],
    open_lots: dict[int, list[list[int]]],
    restorations: list[Restoration],
) -> None:
    lots = open_lots.get(item.sale_id, [])
    need = item.qty
    for lot in reversed(lots):
        layer_id, open_qty, unit_cost = lot
        if open_qty == 0:
            continue
        take = min(need, open_qty)
        lot[1] = open_qty - take
        remaining[layer_id] += take
        need -= take
        restorations.append(
            Restoration(item.return_id, item.sale_id, layer_id, take, take * unit_cost)
        )
        if need == 0:
            return
    raise ConflictError("Возврат больше проданного количества")


def _is_available(layer: Layer, day: str, seq: int) -> bool:
    if layer.occurred_on < day:
        return True
    return layer.occurred_on == day and layer.seq < seq


def _sale_rows(
    sales: tuple[Sale, ...],
    returned_qty: dict[int, int],
    cogs_by_sale: dict[int, int],
    restored_by_sale: dict[int, int],
) -> list[SaleFigures]:
    rows: list[SaleFigures] = []
    for sale in sorted(sales, key=lambda item: (item.occurred_on, item.seq)):
        net_qty = sale.qty - returned_qty.get(sale.sale_id, 0)
        revenue = net_qty * sale.unit_price
        cogs = cogs_by_sale.get(sale.sale_id, 0) - restored_by_sale.get(sale.sale_id, 0)
        expenses = sum(item.amount for item in sale.expenses)
        rows.append(
            SaleFigures(
                sale.sale_id,
                sale.product_id,
                sale.marketplace,
                sale.occurred_on,
                net_qty,
                figures(revenue, cogs, expenses),
            )
        )
    return rows


def _stock(layers: tuple[Layer, ...], result: AllocationResult) -> tuple[StockLine, ...]:
    consumed: dict[int, int] = {}
    for item in result.allocations:
        consumed[item.layer_id] = consumed.get(item.layer_id, 0) + item.qty
    for item in result.restorations:
        consumed[item.layer_id] = consumed.get(item.layer_id, 0) - item.qty
    by_product: dict[int, list[int]] = {}
    for layer in layers:
        left = layer.qty - consumed.get(layer.layer_id, 0)
        if left <= 0:
            continue
        bucket = by_product.setdefault(layer.product_id, [0, 0])
        bucket[0] += left
        bucket[1] += left * layer.unit_cost
    return tuple(
        StockLine(product_id, qty, amount)
        for product_id, (qty, amount) in sorted(by_product.items())
    )


def _qty_by_sale(returns: tuple[GoodsReturn, ...]) -> dict[int, int]:
    totals: dict[int, int] = {}
    for item in returns:
        totals[item.sale_id] = totals.get(item.sale_id, 0) + item.qty
    return totals


def _amount_by_sale(rows: tuple[Allocation, ...] | tuple[Restoration, ...]) -> dict[int, int]:
    totals: dict[int, int] = {}
    for item in rows:
        totals[item.sale_id] = totals.get(item.sale_id, 0) + item.amount
    return totals


def check_period(date_from: str, date_to: str) -> None:
    _check_day(date_from)
    _check_day(date_to)
    if date_from > date_to:
        raise ValidationError("Начало периода позже конца")


def check_layer(layer: Layer) -> None:
    _check_day(layer.occurred_on)
    _check_qty(layer.qty)
    _check_money(layer.unit_cost)


def check_sale(sale: Sale) -> None:
    _check_day(sale.occurred_on)
    _check_qty(sale.qty)
    _check_money(sale.unit_price)
    if sale.marketplace not in {"ozon", "wb"}:
        raise ValidationError("Площадка должна быть Ozon или Wildberries")
    for expense in sale.expenses:
        _check_money(expense.amount)
        if expense.kind not in {"commission", "logistics", "ads"}:
            raise ValidationError("Неизвестный вид расхода")


def check_return(item: GoodsReturn) -> None:
    _check_day(item.occurred_on)
    _check_qty(item.qty)


def _check_day(value: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValidationError("Укажите дату")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise ValidationError("Дата должна быть в формате ГГГГ-ММ-ДД") from None


def _check_qty(qty: int) -> None:
    if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
        raise ValidationError("Количество должно быть целым числом больше нуля")


def _check_money(amount: int) -> None:
    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        raise ValidationError("Цена не может быть отрицательной")
