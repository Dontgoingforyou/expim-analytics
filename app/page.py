import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.db import connect
from app.errors import AppError, ValidationError
from app.ledger import record_purchase, record_sale
from app.models import Expense, PurchaseDraft, SaleDraft
from app.money import format_margin, format_rubles, rubles_to_kopecks
from app.report import Dashboard, SaleRow, list_products, load_report

logger = logging.getLogger(__name__)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters["rubles"] = format_rubles
templates.env.filters["margin"] = format_margin
templates.env.filters["day"] = lambda value: ".".join(reversed(value.split("-")))
router = APIRouter()

NOTICES = {
    "purchase": "Поступление проведено, показатели пересчитаны.",
    "sale": "Продажа проведена, показатели пересчитаны.",
}
PERIOD_NOTE = (
    "Себестоимость продаж учитывает поступления до начала периода. "
    "В слоях остаются партии, купленные раньше."
)


def get_connection(request: Request) -> Iterator[sqlite3.Connection]:
    settings = request.app.state.settings
    connection = connect(settings.database_path, settings.database_timeout)
    try:
        yield connection
    finally:
        connection.close()


@router.get("/", response_class=HTMLResponse)
def show_dashboard(
    request: Request,
    connection: sqlite3.Connection = Depends(get_connection),
    date_from: str = "2026-12-01",
    date_to: str = "2026-12-07",
    sale: int | None = None,
    notice: str = "",
) -> HTMLResponse:
    return _render(request, connection, date_from, date_to, sale, NOTICES.get(notice, ""))


@router.post("/purchases", response_class=HTMLResponse, response_model=None)
def create_purchase(
    request: Request,
    connection: sqlite3.Connection = Depends(get_connection),
    product_id: str = Form(),
    occurred_on: str = Form(),
    qty: str = Form(),
    price: str = Form(),
    date_from: str = Form("2026-12-01"),
    date_to: str = Form("2026-12-07"),
) -> HTMLResponse | RedirectResponse:
    try:
        record_purchase(
            connection,
            PurchaseDraft(
                _parse_int(product_id, "Товар"),
                occurred_on,
                _parse_qty(qty),
                rubles_to_kopecks(price),
            ),
        )
    except AppError as exc:
        return _render(
            request, connection, date_from, date_to, None, "", exc.message, exc.http_status
        )
    return _back(date_from, date_to, "purchase")


@router.post("/sales", response_class=HTMLResponse, response_model=None)
def create_sale(
    request: Request,
    connection: sqlite3.Connection = Depends(get_connection),
    product_id: str = Form(),
    marketplace: str = Form(),
    occurred_on: str = Form(),
    qty: str = Form(),
    price: str = Form(),
    commission: str = Form(""),
    logistics: str = Form(""),
    ads: str = Form(""),
    date_from: str = Form("2026-12-01"),
    date_to: str = Form("2026-12-07"),
) -> HTMLResponse | RedirectResponse:
    try:
        record_sale(
            connection,
            SaleDraft(
                _parse_int(product_id, "Товар"),
                marketplace,
                occurred_on,
                _parse_qty(qty),
                rubles_to_kopecks(price),
                _expenses(commission, logistics, ads),
            ),
        )
    except AppError as exc:
        return _render(
            request, connection, date_from, date_to, None, "", exc.message, exc.http_status
        )
    return _back(date_from, date_to, "sale")


def unhandled(request: Request, exc: Exception) -> HTMLResponse:
    logger.exception("неожиданный сбой")
    return HTMLResponse("<p>Не удалось выполнить операцию.</p>", status_code=500)


def _render(
    request: Request,
    connection: sqlite3.Connection,
    date_from: str,
    date_to: str,
    sale_id: int | None,
    notice: str,
    error: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    products = list_products(connection)
    report: Dashboard | None = None
    try:
        report = load_report(connection, date_from, date_to, sale_id)
    except AppError as exc:
        error = error or exc.message
        status_code = exc.http_status
    selected = _selected(report, sale_id)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "report": report,
            "products": products,
            "selected": selected,
            "notice": notice,
            "error": error,
            "date_from": date_from,
            "date_to": date_to,
            "period_note": PERIOD_NOTE,
            "formula": _formula(report),
            "lead": _lead(report),
            "ranked_products": _ranked(report),
        },
        status_code=status_code,
    )


def _selected(report: Dashboard | None, sale_id: int | None) -> SaleRow | None:
    if report is None or sale_id is None:
        return None
    return next((row for row in report.sales if row.sale_id == sale_id), None)


def _formula(report: Dashboard | None) -> str:
    if report is None:
        return ""
    totals = report.totals
    parts = {row.kind: row.amount for row in report.expenses}
    return (
        f"Прибыль {format_rubles(totals.profit)} = выручка {format_rubles(totals.revenue)} "
        f"− себестоимость {format_rubles(totals.cogs)} "
        f"− комиссия {format_rubles(parts.get('commission', 0))} "
        f"− логистика {format_rubles(parts.get('logistics', 0))} "
        f"− реклама {format_rubles(parts.get('ads', 0))}."
    )


def _lead(report: Dashboard | None) -> str:
    if report is None or not report.sales:
        return "За выбранный период продаж нет. Остатки показаны на конец периода."
    if not report.marketplaces or not report.expenses:
        return "Расходов площадок за период нет."
    place = max(report.marketplaces, key=lambda row: row.figures.expenses)
    kind = max(report.expenses, key=lambda row: row.amount)
    return (
        f"Больше всего расходов на {place.title}: {format_rubles(place.figures.expenses)}. "
        f"Крупнейшая статья — {kind.title.lower()}, {format_rubles(kind.amount)}."
    )


def _ranked(report: Dashboard | None):
    if report is None:
        return ()
    return tuple(sorted(report.products, key=lambda row: row.figures.profit, reverse=True))


def _expenses(commission: str, logistics: str, ads: str) -> tuple[Expense, ...]:
    pairs = (
        ("commission", commission),
        ("logistics", logistics),
        ("ads", ads),
    )
    expenses = []
    for kind, raw in pairs:
        if not raw.strip():
            continue
        amount = rubles_to_kopecks(raw)
        if amount:
            expenses.append(Expense(kind, amount))
    return tuple(expenses)


def _parse_qty(raw: str) -> int:
    value = _parse_int(raw, "Количество")
    if value <= 0:
        raise ValidationError("Количество должно быть целым числом больше нуля")
    return value


def _parse_int(raw: str, label: str) -> int:
    try:
        return int(raw.strip())
    except ValueError:
        raise ValidationError(f"{label} должно быть целым числом") from None


def _back(date_from: str, date_to: str, notice: str) -> RedirectResponse:
    query = urlencode({"date_from": date_from, "date_to": date_to, "notice": notice})
    return RedirectResponse(f"/?{query}", status_code=303)
