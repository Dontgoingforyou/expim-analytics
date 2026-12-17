from fastapi.testclient import TestClient

from app.config import Settings
from app.db import connect
from app.main import create_app, read_health


def test_health_handler_does_not_read_storage(tmp_path) -> None:
    assert read_health() == {"status": "ok"}
    app = create_app(Settings(database_path=tmp_path / "health.sqlite3"))
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_page_shows_sample_totals(tmp_path) -> None:
    app = create_app(Settings(database_path=tmp_path / "page.sqlite3"))
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "1 610 ₽" in response.text
    assert "2 800 ₽" in response.text
    assert "Себестоимость продаж учитывает поступления до начала периода" in response.text


def test_oversell_explains_and_keeps_totals(tmp_path) -> None:
    path = tmp_path / "oversell.sqlite3"
    app = create_app(Settings(database_path=path))
    with TestClient(app) as client:
        connection = connect(path)
        product_a = connection.execute("SELECT id FROM product WHERE name = 'Товар А'").fetchone()[
            "id"
        ]
        connection.close()
        response = client.post(
            "/sales",
            data={
                "product_id": str(product_a),
                "marketplace": "ozon",
                "occurred_on": "2026-12-08",
                "qty": "5",
                "price": "1500",
                "date_from": "2026-12-01",
                "date_to": "2026-12-07",
            },
        )
    assert response.status_code == 409
    assert "Недостаточно остатка" in response.text
    assert "1 610 ₽" in response.text


def test_backdated_purchase_recalculates_profit(tmp_path) -> None:
    path = tmp_path / "backdate.sqlite3"
    app = create_app(Settings(database_path=path))
    with TestClient(app) as client:
        connection = connect(path)
        product_a = connection.execute("SELECT id FROM product WHERE name = 'Товар А'").fetchone()[
            "id"
        ]
        connection.close()
        response = client.post(
            "/purchases",
            data={
                "product_id": str(product_a),
                "occurred_on": "2026-12-02",
                "qty": "1",
                "price": "900",
                "date_from": "2026-12-01",
                "date_to": "2026-12-07",
            },
            follow_redirects=True,
        )
    assert response.status_code == 200
    assert "1 710 ₽" in response.text


def test_empty_period_says_there_are_no_sales(tmp_path) -> None:
    app = create_app(Settings(database_path=tmp_path / "empty.sqlite3"))
    with TestClient(app) as client:
        response = client.get("/?date_from=2026-12-20&date_to=2026-12-25")
    assert response.status_code == 200
    assert "За выбранный период продаж нет" in response.text
