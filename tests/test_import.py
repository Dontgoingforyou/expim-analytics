import sqlite3

import pytest

from app.db import connect, init_db
from app.errors import NotFoundError
from app.import_batch import import_sales
from app.ledger import ensure_product, ensure_sku, record_purchase
from app.models import Expense, IncomingSale, PurchaseDraft


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "import.sqlite3")
    init_db(connection)
    product_a = ensure_product(connection, "Товар А")
    product_b = ensure_product(connection, "Товар Б")
    ensure_sku(connection, product_a, "ozon", "ozon-a")
    ensure_sku(connection, product_a, "wb", "wb-a")
    ensure_sku(connection, product_b, "ozon", "ozon-b")
    record_purchase(connection, PurchaseDraft(product_a, "2026-12-01", 1, 80_000))
    record_purchase(connection, PurchaseDraft(product_a, "2026-12-03", 3, 100_000))
    record_purchase(connection, PurchaseDraft(product_b, "2026-12-04", 5, 60_000))
    yield connection
    connection.close()


def _batch() -> tuple[IncomingSale, ...]:
    return (
        IncomingSale(
            "ozon",
            "op-a",
            "ozon-a",
            "2026-12-05",
            2,
            150_000,
            (
                Expense("commission", 30_000),
                Expense("logistics", 10_000),
                Expense("ads", 15_000),
            ),
        ),
        IncomingSale(
            "wb",
            "op-a-wb",
            "wb-a",
            "2026-12-06",
            1,
            150_000,
            (
                Expense("commission", 15_000),
                Expense("logistics", 5_000),
                Expense("ads", 10_000),
            ),
        ),
        IncomingSale(
            "ozon",
            "op-b",
            "ozon-b",
            "2026-12-07",
            2,
            120_000,
            (
                Expense("commission", 24_000),
                Expense("logistics", 12_000),
                Expense("ads", 8_000),
            ),
        ),
    )


def _revenue(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT COALESCE(SUM(qty * unit_price), 0) AS revenue FROM sale"
    ).fetchone()
    return int(row["revenue"])


def test_repeat_import_does_not_double_revenue(conn: sqlite3.Connection) -> None:
    first = import_sales(conn, _batch())
    assert first.received == 3
    assert first.posted == 3
    assert first.skipped == 0
    assert first.received == first.posted + first.skipped + first.revised
    revenue = _revenue(conn)
    second = import_sales(conn, _batch())
    assert second.posted == 0
    assert second.skipped == 3
    assert second.received == second.posted + second.skipped + second.revised
    assert _revenue(conn) == revenue
    assert conn.execute("SELECT COUNT(*) AS n FROM sale").fetchone()["n"] == 3


def test_changed_operation_creates_revision_and_recalculates(conn: sqlite3.Connection) -> None:
    import_sales(conn, _batch())
    changed = IncomingSale("ozon", "op-a", "ozon-a", "2026-12-05", 1, 150_000)
    result = import_sales(conn, (changed,))
    assert result.revised == 1
    assert result.posted == 0
    revisions = conn.execute(
        """
        SELECT revision FROM import_message
        WHERE marketplace = 'ozon' AND external_id = 'op-a'
        ORDER BY revision
        """
    ).fetchall()
    assert [row["revision"] for row in revisions] == [1, 2]
    cogs = conn.execute(
        """
        SELECT COALESCE(SUM(a.amount), 0) AS amount
        FROM cost_allocation AS a
        JOIN import_message AS m ON m.sale_id = a.sale_id
        WHERE m.external_id = 'op-a' AND m.revision = 2
        """
    ).fetchone()["amount"]
    assert cogs == 80_000
    assert conn.execute("SELECT COUNT(*) AS n FROM sale").fetchone()["n"] == 3


def test_unknown_sku_is_not_posted(conn: sqlite3.Connection) -> None:
    missing = IncomingSale("ozon", "op-x", "no-such", "2026-12-05", 1, 100)
    with pytest.raises(NotFoundError):
        import_sales(conn, (missing,))
    assert conn.execute("SELECT COUNT(*) AS n FROM sale").fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM import_message").fetchone()["n"] == 0
