import logging
import sqlite3

from app.db import immediate_transaction
from app.errors import ConflictError, NotFoundError, ValidationError
from app.fifo import allocate, check_layer, check_return, check_sale
from app.models import (
    AllocationResult,
    GoodsReturn,
    Layer,
    PurchaseDraft,
    ReturnDraft,
    Sale,
    SaleDraft,
)

logger = logging.getLogger(__name__)


def ensure_product(connection: sqlite3.Connection, name: str) -> int:
    cleaned = name.strip()
    if not cleaned:
        raise ValidationError("Укажите товар")
    found = connection.execute(
        "SELECT id FROM product WHERE name = ?",
        (cleaned,),
    ).fetchone()
    if found is not None:
        return int(found["id"])
    cursor = connection.execute("INSERT INTO product (name) VALUES (?)", (cleaned,))
    return int(cursor.lastrowid)


def ensure_sku(
    connection: sqlite3.Connection,
    product_id: int,
    marketplace: str,
    external_id: str,
) -> None:
    _require_product(connection, product_id)
    connection.execute(
        """
        INSERT INTO marketplace_sku (product_id, marketplace, external_id)
        VALUES (?, ?, ?)
        ON CONFLICT (marketplace, external_id) DO NOTHING
        """,
        (product_id, marketplace, external_id),
    )


def record_purchase(connection: sqlite3.Connection, draft: PurchaseDraft) -> int:
    check_layer(Layer(0, draft.product_id, draft.occurred_on, 0, draft.qty, draft.unit_cost))
    try:
        with immediate_transaction(connection):
            _require_product(connection, draft.product_id)
            cursor = connection.execute(
                """
                INSERT INTO purchase (product_id, occurred_on, qty, unit_cost, seq)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    draft.product_id,
                    draft.occurred_on,
                    draft.qty,
                    draft.unit_cost,
                    _next_seq(connection),
                ),
            )
            purchase_id = int(cursor.lastrowid)
            _rebuild(connection, draft.product_id)
    except ConflictError:
        logger.warning("поступление не проведено, товар %s", draft.product_id)
        raise
    logger.info("проведено поступление %s", purchase_id)
    return purchase_id


def record_sale(connection: sqlite3.Connection, draft: SaleDraft) -> int:
    check_sale(
        Sale(
            0,
            draft.product_id,
            draft.marketplace,
            draft.occurred_on,
            0,
            draft.qty,
            draft.unit_price,
            draft.expenses,
        )
    )
    try:
        with immediate_transaction(connection):
            sale_id = add_sale(connection, draft)
    except ConflictError:
        logger.warning("продажа не проведена, товар %s", draft.product_id)
        raise
    logger.info("проведена продажа %s", sale_id)
    return sale_id


def record_return(connection: sqlite3.Connection, draft: ReturnDraft) -> int:
    check_return(GoodsReturn(0, draft.sale_id, draft.occurred_on, 0, draft.qty))
    try:
        with immediate_transaction(connection):
            product_id = _product_of_sale(connection, draft.sale_id)
            cursor = connection.execute(
                """
                INSERT INTO stock_return (sale_id, occurred_on, qty, seq)
                VALUES (?, ?, ?, ?)
                """,
                (draft.sale_id, draft.occurred_on, draft.qty, _next_seq(connection)),
            )
            return_id = int(cursor.lastrowid)
            _rebuild(connection, product_id)
    except ConflictError:
        logger.warning("возврат не проведён, продажа %s", draft.sale_id)
        raise
    logger.info("проведён возврат %s", return_id)
    return return_id


def add_sale(connection: sqlite3.Connection, draft: SaleDraft) -> int:
    """Без своей транзакции: вызывающий уже держит immediate_transaction."""
    sale_id = _insert_sale(connection, draft)
    _rebuild(connection, draft.product_id)
    return sale_id


def replace_sale(connection: sqlite3.Connection, sale_id: int, draft: SaleDraft) -> None:
    """Новая ревизия импорта меняет проводку, старое сырьё остаётся в import_message."""
    try:
        with immediate_transaction(connection):
            update_sale(connection, sale_id, draft)
    except ConflictError:
        logger.warning("правка продажи не проведена, продажа %s", sale_id)
        raise
    logger.info("пересчитана продажа %s", sale_id)


def update_sale(connection: sqlite3.Connection, sale_id: int, draft: SaleDraft) -> None:
    """Без своей транзакции: вызывающий уже держит immediate_transaction."""
    check_sale(
        Sale(
            sale_id,
            draft.product_id,
            draft.marketplace,
            draft.occurred_on,
            0,
            draft.qty,
            draft.unit_price,
            draft.expenses,
        )
    )
    current = _require_sale(connection, sale_id)
    if int(current["product_id"]) != draft.product_id:
        raise ValidationError("Менять товар у уже проведённой операции нельзя")
    connection.execute(
        """
        UPDATE sale
        SET marketplace = ?, occurred_on = ?, qty = ?, unit_price = ?
        WHERE id = ?
        """,
        (draft.marketplace, draft.occurred_on, draft.qty, draft.unit_price, sale_id),
    )
    connection.execute("DELETE FROM sale_expense WHERE sale_id = ?", (sale_id,))
    _insert_expenses(connection, sale_id, draft)
    _rebuild(connection, draft.product_id)


def _insert_sale(connection: sqlite3.Connection, draft: SaleDraft) -> int:
    _require_product(connection, draft.product_id)
    cursor = connection.execute(
        """
        INSERT INTO sale (product_id, marketplace, occurred_on, qty, unit_price, seq)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            draft.product_id,
            draft.marketplace,
            draft.occurred_on,
            draft.qty,
            draft.unit_price,
            _next_seq(connection),
        ),
    )
    sale_id = int(cursor.lastrowid)
    _insert_expenses(connection, sale_id, draft)
    return sale_id


def _insert_expenses(connection: sqlite3.Connection, sale_id: int, draft: SaleDraft) -> None:
    connection.executemany(
        "INSERT INTO sale_expense (sale_id, kind, amount) VALUES (?, ?, ?)",
        [(sale_id, expense.kind, expense.amount) for expense in draft.expenses],
    )


def _rebuild(connection: sqlite3.Connection, product_id: int) -> None:
    purchases = connection.execute(
        """
        SELECT id, occurred_on, seq, qty, unit_cost
        FROM purchase
        WHERE product_id = ?
        ORDER BY occurred_on, seq
        """,
        (product_id,),
    ).fetchall()
    sales = connection.execute(
        """
        SELECT id, marketplace, occurred_on, seq, qty, unit_price
        FROM sale
        WHERE product_id = ?
        ORDER BY occurred_on, seq
        """,
        (product_id,),
    ).fetchall()
    sale_ids = [int(row["id"]) for row in sales]
    returns = _returns_of(connection, sale_ids)
    result = allocate(
        tuple(
            Layer(
                int(row["id"]),
                product_id,
                str(row["occurred_on"]),
                int(row["seq"]),
                int(row["qty"]),
                int(row["unit_cost"]),
            )
            for row in purchases
        ),
        tuple(
            Sale(
                int(row["id"]),
                product_id,
                str(row["marketplace"]),
                str(row["occurred_on"]),
                int(row["seq"]),
                int(row["qty"]),
                int(row["unit_price"]),
            )
            for row in sales
        ),
        tuple(
            GoodsReturn(
                int(row["id"]),
                int(row["sale_id"]),
                str(row["occurred_on"]),
                int(row["seq"]),
                int(row["qty"]),
            )
            for row in returns
        ),
    )
    _replace_allocations(connection, sale_ids, [int(row["id"]) for row in returns], result)


def _returns_of(connection: sqlite3.Connection, sale_ids: list[int]) -> list[sqlite3.Row]:
    if not sale_ids:
        return []
    marks = ",".join("?" for _ in sale_ids)
    return connection.execute(
        f"""
        SELECT id, sale_id, occurred_on, seq, qty
        FROM stock_return
        WHERE sale_id IN ({marks})
        ORDER BY occurred_on, seq
        """,
        sale_ids,
    ).fetchall()


def _replace_allocations(
    connection: sqlite3.Connection,
    sale_ids: list[int],
    return_ids: list[int],
    result: AllocationResult,
) -> None:
    _delete_where_in(connection, "DELETE FROM cost_allocation WHERE sale_id IN", sale_ids)
    _delete_where_in(connection, "DELETE FROM return_restoration WHERE return_id IN", return_ids)
    connection.executemany(
        """
        INSERT INTO cost_allocation (sale_id, purchase_id, qty, amount)
        VALUES (?, ?, ?, ?)
        """,
        [(item.sale_id, item.layer_id, item.qty, item.amount) for item in result.allocations],
    )
    connection.executemany(
        """
        INSERT INTO return_restoration (return_id, sale_id, purchase_id, qty, amount)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (item.return_id, item.sale_id, item.layer_id, item.qty, item.amount)
            for item in result.restorations
        ],
    )


def _delete_where_in(connection: sqlite3.Connection, statement: str, ids: list[int]) -> None:
    if not ids:
        return
    marks = ",".join("?" for _ in ids)
    connection.execute(f"{statement} ({marks})", ids)


def _next_seq(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        """
        SELECT COALESCE(MAX(seq), 0) + 1 AS seq
        FROM (
            SELECT seq FROM purchase
            UNION ALL
            SELECT seq FROM sale
            UNION ALL
            SELECT seq FROM stock_return
        )
        """
    ).fetchone()
    return int(row["seq"])


def _require_product(connection: sqlite3.Connection, product_id: int) -> None:
    found = connection.execute("SELECT id FROM product WHERE id = ?", (product_id,)).fetchone()
    if found is None:
        raise NotFoundError("Товар не найден")


def _product_of_sale(connection: sqlite3.Connection, sale_id: int) -> int:
    return int(_require_sale(connection, sale_id)["product_id"])


def _require_sale(connection: sqlite3.Connection, sale_id: int) -> sqlite3.Row:
    found = connection.execute(
        "SELECT id, product_id FROM sale WHERE id = ?",
        (sale_id,),
    ).fetchone()
    if found is None:
        raise NotFoundError("Продажа не найдена")
    return found
