from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Expense:
    kind: str
    amount: int


@dataclass(frozen=True)
class Layer:
    layer_id: int
    product_id: int
    occurred_on: str
    seq: int
    qty: int
    unit_cost: int


@dataclass(frozen=True)
class Sale:
    sale_id: int
    product_id: int
    marketplace: str
    occurred_on: str
    seq: int
    qty: int
    unit_price: int
    expenses: tuple[Expense, ...] = ()


@dataclass(frozen=True)
class GoodsReturn:
    return_id: int
    sale_id: int
    occurred_on: str
    seq: int
    qty: int


@dataclass(frozen=True)
class Allocation:
    sale_id: int
    layer_id: int
    qty: int
    amount: int


@dataclass(frozen=True)
class Restoration:
    return_id: int
    sale_id: int
    layer_id: int
    qty: int
    amount: int


@dataclass(frozen=True)
class AllocationResult:
    allocations: tuple[Allocation, ...]
    restorations: tuple[Restoration, ...]


@dataclass(frozen=True)
class Figures:
    revenue: int
    cogs: int
    expenses: int
    profit: int
    margin: Decimal | None


@dataclass(frozen=True)
class SaleFigures:
    sale_id: int
    product_id: int
    marketplace: str
    occurred_on: str
    qty: int
    figures: Figures


@dataclass(frozen=True)
class StockLine:
    product_id: int
    qty: int
    amount: int


@dataclass(frozen=True)
class Report:
    totals: Figures
    sales: tuple[SaleFigures, ...]
    stock: tuple[StockLine, ...]
    stock_amount: int


@dataclass(frozen=True)
class PurchaseDraft:
    product_id: int
    occurred_on: str
    qty: int
    unit_cost: int


@dataclass(frozen=True)
class SaleDraft:
    product_id: int
    marketplace: str
    occurred_on: str
    qty: int
    unit_price: int
    expenses: tuple[Expense, ...] = ()


@dataclass(frozen=True)
class ReturnDraft:
    sale_id: int
    occurred_on: str
    qty: int


@dataclass(frozen=True)
class IncomingSale:
    marketplace: str
    external_id: str
    product_external_id: str
    occurred_on: str
    qty: int
    unit_price: int
    expenses: tuple[Expense, ...] = ()
    body: str = ""


@dataclass(frozen=True)
class ImportResult:
    received: int
    posted: int
    skipped: int
    revised: int
