import sqlite3

import pytest

from app.db import connect, init_db
from app.report import load_report
from tests.test_ledger import post_sample


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "report.sqlite3")
    init_db(connection)
    post_sample(connection)
    yield connection
    connection.close()


def test_full_period_matches_sample(conn: sqlite3.Connection) -> None:
    report = load_report(conn, "2026-12-01", "2026-12-07")
    assert report.totals.profit == 161_000
    assert report.totals.revenue == 690_000
    assert report.stock_amount == 280_000
    assert [(line.product_name, line.qty, line.amount) for line in report.stock] == [
        ("Товар А", 1, 100_000),
        ("Товар Б", 3, 180_000),
    ]


def test_period_keeps_cogs_of_layers_opened_earlier(conn: sqlite3.Connection) -> None:
    report = load_report(conn, "2026-12-06", "2026-12-07")
    assert [sale.occurred_on for sale in report.sales] == ["2026-12-06", "2026-12-07"]
    wb = report.sales[0]
    assert wb.figures.cogs == 100_000
    assert report.totals.profit == 96_000


def test_selected_sale_shows_both_layers(conn: sqlite3.Connection) -> None:
    sale_id = conn.execute("SELECT id FROM sale WHERE occurred_on = '2026-12-05'").fetchone()["id"]
    report = load_report(conn, "2026-12-01", "2026-12-07", sale_id)
    assert [(layer.qty, layer.amount) for layer in report.layers] == [(1, 80_000), (1, 100_000)]


def test_sale_list_query_count_does_not_grow_with_rows(conn: sqlite3.Connection) -> None:
    queries: list[str] = []
    conn.set_trace_callback(queries.append)
    load_report(conn, "2026-12-01", "2026-12-07")
    assert len(queries) == 3
