import sqlite3
from dataclasses import dataclass

from app.config import ROOT
from app.fifo import check_period
from app.models import Figures
from app.money import figures

REPORT_SQL = ROOT / "sql" / "report.sql"
MARKETPLACES = {"ozon": "Ozon", "wb": "Wildberries"}
EXPENSE_TITLES = {
    "commission": "Комиссия",
    "logistics": "Логистика",
    "ads": "Реклама",
}


@dataclass(frozen=True)
class SaleRow:
    sale_id: int
    product_name: str
    marketplace: str
    marketplace_title: str
    occurred_on: str
    qty: int
    unit_price: int
    figures: Figures
    commission: int
    logistics: int
    ads: int


@dataclass(frozen=True)
class GroupRow:
    key: str
    title: str
    figures: Figures


@dataclass(frozen=True)
class ExpenseRow:
    kind: str
    title: str
    amount: int


@dataclass(frozen=True)
class StockRow:
    product_name: str
    qty: int
    amount: int


@dataclass(frozen=True)
class PurchaseRow:
    occurred_on: str
    product_name: str
    qty: int
    unit_cost: int
    amount: int
    in_period: bool


@dataclass(frozen=True)
class LayerRow:
    occurred_on: str
    qty: int
    unit_cost: int
    amount: int
    restored: bool


@dataclass(frozen=True)
class Dashboard:
    date_from: str
    date_to: str
    totals: Figures
    sales: tuple[SaleRow, ...]
    products: tuple[GroupRow, ...]
    marketplaces: tuple[GroupRow, ...]
    expenses: tuple[ExpenseRow, ...]
    stock: tuple[StockRow, ...]
    stock_amount: int
    purchases: tuple[PurchaseRow, ...]
    layers: tuple[LayerRow, ...]
    selected_sale_id: int | None


def list_products(connection: sqlite3.Connection) -> tuple[tuple[int, str], ...]:
    return tuple(
        (int(row["id"]), str(row["name"]))
        for row in connection.execute("SELECT id, name FROM product ORDER BY name")
    )


def load_report(
    connection: sqlite3.Connection,
    date_from: str,
    date_to: str,
    sale_id: int | None = None,
) -> Dashboard:
    check_period(date_from, date_to)
    statements = _statements(REPORT_SQL.read_text(encoding="utf-8"))
    period = {"date_from": date_from, "date_to": date_to}
    sales = _sales(connection, statements["sales"], period)
    stock = _stock(connection, statements["stock"], period)
    purchases = _purchases(connection, statements["purchases"], period, date_from)
    layers = _layers(connection, statements, sale_id)
    return Dashboard(
        date_from,
        date_to,
        _totals(sales),
        sales,
        _groups(sales, lambda row: row.product_name, lambda row: row.product_name),
        _groups(sales, lambda row: row.marketplace, lambda row: row.marketplace_title),
        _expenses(sales),
        stock,
        sum(row.amount for row in stock),
        purchases,
        layers,
        sale_id,
    )


def _sales(
    connection: sqlite3.Connection,
    statement: str,
    period: dict[str, str],
) -> tuple[SaleRow, ...]:
    rows = []
    for row in connection.execute(statement, period):
        net_qty = int(row["qty"]) - int(row["returned_qty"])
        revenue = net_qty * int(row["unit_price"])
        cogs = int(row["allocated"]) - int(row["restored"])
        expenses = int(row["commission"]) + int(row["logistics"]) + int(row["ads"])
        code = str(row["marketplace"])
        rows.append(
            SaleRow(
                int(row["sale_id"]),
                str(row["product_name"]),
                code,
                MARKETPLACES.get(code, code),
                str(row["occurred_on"]),
                net_qty,
                int(row["unit_price"]),
                figures(revenue, cogs, expenses),
                int(row["commission"]),
                int(row["logistics"]),
                int(row["ads"]),
            )
        )
    return tuple(rows)


def _stock(
    connection: sqlite3.Connection,
    statement: str,
    period: dict[str, str],
) -> tuple[StockRow, ...]:
    return tuple(
        StockRow(str(row["product_name"]), int(row["qty"]), int(row["amount"]))
        for row in connection.execute(statement, period)
    )


def _purchases(
    connection: sqlite3.Connection,
    statement: str,
    period: dict[str, str],
    date_from: str,
) -> tuple[PurchaseRow, ...]:
    return tuple(
        PurchaseRow(
            str(row["occurred_on"]),
            str(row["product_name"]),
            int(row["qty"]),
            int(row["unit_cost"]),
            int(row["amount"]),
            str(row["occurred_on"]) >= date_from,
        )
        for row in connection.execute(statement, period)
    )


def _layers(
    connection: sqlite3.Connection,
    statements: dict[str, str],
    sale_id: int | None,
) -> tuple[LayerRow, ...]:
    if sale_id is None:
        return ()
    params = {"sale_id": sale_id}
    taken = [
        LayerRow(
            str(row["occurred_on"]),
            int(row["qty"]),
            int(row["unit_cost"]),
            int(row["amount"]),
            False,
        )
        for row in connection.execute(statements["layers"], params)
    ]
    given = [
        LayerRow(
            str(row["occurred_on"]),
            int(row["qty"]),
            int(row["unit_cost"]),
            int(row["amount"]),
            True,
        )
        for row in connection.execute(statements["restorations"], params)
    ]
    return tuple(taken + given)


def _totals(sales: tuple[SaleRow, ...]) -> Figures:
    return figures(
        sum(row.figures.revenue for row in sales),
        sum(row.figures.cogs for row in sales),
        sum(row.figures.expenses for row in sales),
    )


def _groups(sales: tuple[SaleRow, ...], key_of, title_of) -> tuple[GroupRow, ...]:
    buckets: dict[str, list[int | str]] = {}
    for row in sales:
        key = key_of(row)
        bucket = buckets.setdefault(key, [0, 0, 0, title_of(row)])
        bucket[0] = int(bucket[0]) + row.figures.revenue
        bucket[1] = int(bucket[1]) + row.figures.cogs
        bucket[2] = int(bucket[2]) + row.figures.expenses
    return tuple(
        GroupRow(key, str(bucket[3]), figures(int(bucket[0]), int(bucket[1]), int(bucket[2])))
        for key, bucket in buckets.items()
    )


def _expenses(sales: tuple[SaleRow, ...]) -> tuple[ExpenseRow, ...]:
    totals = {"commission": 0, "logistics": 0, "ads": 0}
    for row in sales:
        totals["commission"] += row.commission
        totals["logistics"] += row.logistics
        totals["ads"] += row.ads
    return tuple(
        ExpenseRow(kind, EXPENSE_TITLES[kind], amount) for kind, amount in totals.items() if amount
    )


def _statements(text: str) -> dict[str, str]:
    named: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("-- name:"):
            current = line.split(":", 1)[1].strip()
            named[current] = []
            continue
        if current is not None:
            named[current].append(line)
    return {name: "\n".join(lines).strip().rstrip(";") for name, lines in named.items()}
