import sqlite3

from app.import_batch import import_sales
from app.ledger import ensure_product, ensure_sku, record_purchase
from app.models import Expense, IncomingSale, PurchaseDraft


def load_sample(connection: sqlite3.Connection) -> bool:
    existing = connection.execute("SELECT COUNT(*) AS n FROM product").fetchone()["n"]
    if existing:
        return False
    product_a = ensure_product(connection, "Товар А")
    product_b = ensure_product(connection, "Товар Б")
    ensure_sku(connection, product_a, "ozon", "ozon-a")
    ensure_sku(connection, product_a, "wb", "wb-a")
    ensure_sku(connection, product_b, "ozon", "ozon-b")
    for draft in purchase_drafts(product_a, product_b):
        record_purchase(connection, draft)
    import_sales(connection, incoming_sales())
    return True


def purchase_drafts(product_a: int, product_b: int) -> tuple[PurchaseDraft, ...]:
    return (
        PurchaseDraft(product_a, "2026-12-01", 1, 80_000),
        PurchaseDraft(product_a, "2026-12-03", 3, 100_000),
        PurchaseDraft(product_b, "2026-12-04", 5, 60_000),
    )


def incoming_sales() -> tuple[IncomingSale, ...]:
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
