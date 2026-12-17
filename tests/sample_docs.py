"""Образец декабря 2026. Идентификаторы и порядок ввода фиксированы."""

from app.models import Expense, GoodsReturn, Layer, Sale

PRODUCT_A = 1
PRODUCT_B = 2


def december_layers() -> tuple[Layer, ...]:
    return (
        Layer(1, PRODUCT_A, "2026-12-01", 1, 1, 80_000),
        Layer(2, PRODUCT_A, "2026-12-03", 2, 3, 100_000),
        Layer(3, PRODUCT_B, "2026-12-04", 3, 5, 60_000),
    )


def december_sales() -> tuple[Sale, ...]:
    return (
        Sale(
            1,
            PRODUCT_A,
            "ozon",
            "2026-12-05",
            4,
            2,
            150_000,
            (
                Expense("commission", 30_000),
                Expense("logistics", 10_000),
                Expense("ads", 15_000),
            ),
        ),
        Sale(
            2,
            PRODUCT_A,
            "wb",
            "2026-12-06",
            5,
            1,
            150_000,
            (
                Expense("commission", 15_000),
                Expense("logistics", 5_000),
                Expense("ads", 10_000),
            ),
        ),
        Sale(
            3,
            PRODUCT_B,
            "ozon",
            "2026-12-07",
            6,
            2,
            120_000,
            (
                Expense("commission", 24_000),
                Expense("logistics", 12_000),
                Expense("ads", 8_000),
            ),
        ),
    )


def full_return_of_first_sale() -> GoodsReturn:
    return GoodsReturn(1, 1, "2026-12-08", 7, 2)
