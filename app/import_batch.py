import json
import logging
import sqlite3
from collections.abc import Sequence

from app.db import immediate_transaction
from app.errors import NotFoundError
from app.fifo import check_sale
from app.ledger import add_sale, update_sale
from app.models import ImportResult, IncomingSale, Sale, SaleDraft

logger = logging.getLogger(__name__)


def import_sales(
    connection: sqlite3.Connection,
    incoming: Sequence[IncomingSale],
) -> ImportResult:
    posted = 0
    skipped = 0
    revised = 0
    for item in incoming:
        outcome = _import_one(connection, item)
        if outcome == "posted":
            posted += 1
        elif outcome == "skipped":
            skipped += 1
        else:
            revised += 1
    result = ImportResult(len(incoming), posted, skipped, revised)
    logger.info(
        "загрузка продаж: пришло %s, проведено %s, пропущено %s, ревизий %s",
        result.received,
        result.posted,
        result.skipped,
        result.revised,
    )
    return result


def _import_one(connection: sqlite3.Connection, item: IncomingSale) -> str:
    draft = _draft(connection, item)
    canonical = _canonical(item)
    with immediate_transaction(connection):
        latest = connection.execute(
            """
            SELECT revision, body, sale_id
            FROM import_message
            WHERE marketplace = ? AND external_id = ?
            ORDER BY revision DESC
            LIMIT 1
            """,
            (item.marketplace, item.external_id),
        ).fetchone()
        if latest is not None and str(latest["body"]) == canonical:
            return "skipped"
        if latest is None:
            sale_id = add_sale(connection, draft)
            _remember(connection, item, canonical, 1, sale_id)
            return "posted"
        sale_id = int(latest["sale_id"])
        update_sale(connection, sale_id, draft)
        _remember(connection, item, canonical, int(latest["revision"]) + 1, sale_id)
        return "revised"


def _draft(connection: sqlite3.Connection, item: IncomingSale) -> SaleDraft:
    product_id = _product_id(connection, item.marketplace, item.product_external_id)
    draft = SaleDraft(
        product_id,
        item.marketplace,
        item.occurred_on,
        item.qty,
        item.unit_price,
        item.expenses,
    )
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
    return draft


def _product_id(connection: sqlite3.Connection, marketplace: str, external_id: str) -> int:
    found = connection.execute(
        """
        SELECT product_id
        FROM marketplace_sku
        WHERE marketplace = ? AND external_id = ?
        """,
        (marketplace, external_id),
    ).fetchone()
    if found is None:
        raise NotFoundError("Товар площадки не сопоставлен")
    return int(found["product_id"])


def _remember(
    connection: sqlite3.Connection,
    item: IncomingSale,
    canonical: str,
    revision: int,
    sale_id: int,
) -> None:
    connection.execute(
        """
        INSERT INTO import_message (marketplace, external_id, revision, body, sale_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        (item.marketplace, item.external_id, revision, canonical, sale_id),
    )


def _canonical(item: IncomingSale) -> str:
    if item.body:
        return item.body
    payload = {
        "expenses": sorted((expense.kind, expense.amount) for expense in item.expenses),
        "external_id": item.external_id,
        "marketplace": item.marketplace,
        "occurred_on": item.occurred_on,
        "product_external_id": item.product_external_id,
        "qty": item.qty,
        "unit_price": item.unit_price,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
