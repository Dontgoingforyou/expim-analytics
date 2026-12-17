import pytest

from app.errors import ConflictError, ValidationError
from app.fifo import allocate, build_report
from app.models import Layer, Sale
from tests.sample_docs import december_layers, december_sales, full_return_of_first_sale


def test_sample_profit_and_stock() -> None:
    report = build_report(december_layers(), december_sales(), "2026-12-01", "2026-12-07")
    assert report.totals.revenue == 690_000
    assert report.totals.cogs == 400_000
    assert report.totals.expenses == 129_000
    assert report.totals.profit == 161_000
    assert report.stock_amount == 280_000
    stock = {line.product_id: (line.qty, line.amount) for line in report.stock}
    assert stock[1] == (1, 100_000)
    assert stock[2] == (3, 180_000)


def test_sale_on_5_december_takes_both_layers() -> None:
    result = allocate(december_layers(), december_sales())
    taken = sorted((item.qty, item.amount) for item in result.allocations if item.sale_id == 1)
    assert taken == [(1, 80_000), (1, 100_000)]


def test_backdated_purchase_changes_cogs() -> None:
    layers = (
        *december_layers(),
        Layer(4, 1, "2026-12-02", 8, 1, 90_000),
    )
    report = build_report(layers, december_sales(), "2026-12-01", "2026-12-07")
    first = next(sale for sale in report.sales if sale.sale_id == 1)
    assert first.figures.cogs == 170_000


def test_period_keeps_layers_before_its_start() -> None:
    report = build_report(december_layers(), december_sales(), "2026-12-06", "2026-12-07")
    assert [sale.sale_id for sale in report.sales] == [2, 3]
    wb = report.sales[0]
    assert wb.figures.cogs == 100_000
    assert report.totals.profit == 96_000


def test_zero_revenue_has_no_margin() -> None:
    layers = (Layer(1, 1, "2026-12-01", 1, 1, 80_000),)
    sales = (Sale(1, 1, "ozon", "2026-12-02", 2, 1, 0),)
    report = build_report(layers, sales, "2026-12-01", "2026-12-02")
    assert report.totals.revenue == 0
    assert report.totals.margin is None


def test_return_restores_original_cost_not_sale_price() -> None:
    result = allocate(december_layers(), december_sales(), (full_return_of_first_sale(),))
    restored = sorted((item.qty, item.amount) for item in result.restorations)
    assert restored == [(1, 80_000), (1, 100_000)]
    assert all(item.amount != 150_000 for item in result.restorations)
    report = build_report(
        december_layers(),
        december_sales(),
        "2026-12-01",
        "2026-12-08",
        (full_return_of_first_sale(),),
    )
    stock = {line.product_id: (line.qty, line.amount) for line in report.stock}
    assert stock[1] == (3, 280_000)


def test_sale_above_stock_is_rejected() -> None:
    sales = (Sale(1, 1, "ozon", "2026-12-05", 4, 5, 150_000),)
    with pytest.raises(ConflictError):
        allocate(december_layers(), sales)


@pytest.mark.parametrize("qty", [0, -1])
def test_non_positive_qty_is_rejected(qty: int) -> None:
    layers = (Layer(1, 1, "2026-12-01", 1, qty, 80_000),)
    with pytest.raises(ValidationError):
        build_report(layers, (), "2026-12-01", "2026-12-01")


def test_negative_price_is_rejected() -> None:
    layers = (Layer(1, 1, "2026-12-01", 1, 1, -1),)
    with pytest.raises(ValidationError):
        build_report(layers, (), "2026-12-01", "2026-12-01")


def test_empty_date_is_rejected() -> None:
    layers = (Layer(1, 1, "", 1, 1, 80_000),)
    with pytest.raises(ValidationError):
        build_report(layers, (), "2026-12-01", "2026-12-01")
