import sqlite3

import pytest

from app.db import connect, init_db
from app.errors import ConflictError, NotFoundError
from app.ledger import ensure_product, record_purchase, record_return, record_sale
from app.models import Expense, PurchaseDraft, ReturnDraft, SaleDraft


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "ledger.sqlite3")
    init_db(connection)
    yield connection
    connection.close()


def _expenses_a_ozon() -> tuple[Expense, ...]:
    return (
        Expense("commission", 30_000),
        Expense("logistics", 10_000),
        Expense("ads", 15_000),
    )


def _expenses_a_wb() -> tuple[Expense, ...]:
    return (
        Expense("commission", 15_000),
        Expense("logistics", 5_000),
        Expense("ads", 10_000),
    )


def _expenses_b() -> tuple[Expense, ...]:
    return (
        Expense("commission", 24_000),
        Expense("logistics", 12_000),
        Expense("ads", 8_000),
    )


def post_sample(conn: sqlite3.Connection) -> tuple[int, int]:
    product_a = ensure_product(conn, "Товар А")
    product_b = ensure_product(conn, "Товар Б")
    record_purchase(conn, PurchaseDraft(product_a, "2026-12-01", 1, 80_000))
    record_purchase(conn, PurchaseDraft(product_a, "2026-12-03", 3, 100_000))
    record_purchase(conn, PurchaseDraft(product_b, "2026-12-04", 5, 60_000))
    record_sale(conn, SaleDraft(product_a, "ozon", "2026-12-05", 2, 150_000, _expenses_a_ozon()))
    record_sale(conn, SaleDraft(product_a, "wb", "2026-12-06", 1, 150_000, _expenses_a_wb()))
    record_sale(conn, SaleDraft(product_b, "ozon", "2026-12-07", 2, 120_000, _expenses_b()))
    return product_a, product_b


def test_sample_persists_fifo_split(conn: sqlite3.Connection) -> None:
    post_sample(conn)
    rows = conn.execute(
        """
        SELECT a.qty, a.amount
        FROM cost_allocation AS a
        JOIN sale AS s ON s.id = a.sale_id
        WHERE s.occurred_on = '2026-12-05'
        ORDER BY a.amount
        """
    ).fetchall()
    assert [(row["qty"], row["amount"]) for row in rows] == [(1, 80_000), (1, 100_000)]


def test_oversell_does_not_insert_sale(conn: sqlite3.Connection) -> None:
    product_a, _product_b = post_sample(conn)
    sales_before = conn.execute("SELECT COUNT(*) AS n FROM sale").fetchone()["n"]
    allocations_before = conn.execute("SELECT COUNT(*) AS n FROM cost_allocation").fetchone()["n"]
    with pytest.raises(ConflictError):
        record_sale(conn, SaleDraft(product_a, "ozon", "2026-12-08", 5, 150_000))
    assert conn.execute("SELECT COUNT(*) AS n FROM sale").fetchone()["n"] == sales_before
    allocations_after = conn.execute("SELECT COUNT(*) AS n FROM cost_allocation").fetchone()["n"]
    assert allocations_after == allocations_before


def test_backdated_purchase_rewrites_saved_cogs(conn: sqlite3.Connection) -> None:
    product_a, _product_b = post_sample(conn)
    record_purchase(conn, PurchaseDraft(product_a, "2026-12-02", 1, 90_000))
    cogs = conn.execute(
        """
        SELECT COALESCE(SUM(a.amount), 0) AS amount
        FROM cost_allocation AS a
        JOIN sale AS s ON s.id = a.sale_id
        WHERE s.occurred_on = '2026-12-05'
        """
    ).fetchone()["amount"]
    assert cogs == 170_000


def test_return_restores_cost_without_new_purchase(conn: sqlite3.Connection) -> None:
    post_sample(conn)
    purchases_before = conn.execute("SELECT COUNT(*) AS n FROM purchase").fetchone()["n"]
    sale_id = conn.execute("SELECT id FROM sale WHERE occurred_on = '2026-12-05'").fetchone()["id"]
    record_return(conn, ReturnDraft(sale_id, "2026-12-08", 2))
    assert conn.execute("SELECT COUNT(*) AS n FROM purchase").fetchone()["n"] == purchases_before
    assert (
        conn.execute("SELECT COUNT(*) AS n FROM purchase WHERE unit_cost = 150000").fetchone()["n"]
        == 0
    )
    restored = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS amount FROM return_restoration"
    ).fetchone()["amount"]
    assert restored == 180_000


def test_unknown_product_is_not_posted(conn: sqlite3.Connection) -> None:
    with pytest.raises(NotFoundError):
        record_purchase(conn, PurchaseDraft(99, "2026-12-01", 1, 80_000))
    assert conn.execute("SELECT COUNT(*) AS n FROM purchase").fetchone()["n"] == 0


def test_units_and_money_stay_balanced(conn: sqlite3.Connection) -> None:
    post_sample(conn)
    purchased_qty, purchased_amount = conn.execute(
        """
        SELECT COALESCE(SUM(qty), 0) AS qty,
               COALESCE(SUM(qty * unit_cost), 0) AS amount
        FROM purchase
        """
    ).fetchone()
    sold_qty = conn.execute("SELECT COALESCE(SUM(qty), 0) AS qty FROM sale").fetchone()["qty"]
    cogs = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS amount FROM cost_allocation"
    ).fetchone()["amount"]
    rows = conn.execute(
        """
        SELECT pu.qty, pu.unit_cost,
               COALESCE(SUM(a.qty), 0) AS allocated
        FROM purchase AS pu
        LEFT JOIN cost_allocation AS a ON a.purchase_id = pu.id
        GROUP BY pu.id
        """
    ).fetchall()
    left_qty = sum(row["qty"] - row["allocated"] for row in rows)
    left_amount = sum((row["qty"] - row["allocated"]) * row["unit_cost"] for row in rows)
    assert purchased_qty - sold_qty == left_qty
    assert purchased_amount == cogs + left_amount
