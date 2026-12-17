-- Прототип на SQLite. Типы INTEGER и TEXT и ограничения переносятся на PostgreSQL.
-- Первичный ключ там станет identity. Деньги — копейки, день — ГГГГ-ММ-ДД.

CREATE TABLE IF NOT EXISTS product (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_product_name ON product (name);

CREATE TABLE IF NOT EXISTS marketplace_sku (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES product (id),
    marketplace TEXT NOT NULL CHECK (marketplace IN ('ozon', 'wb')),
    external_id TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_marketplace_sku_marketplace_external_id
    ON marketplace_sku (marketplace, external_id);

CREATE TABLE IF NOT EXISTS purchase (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES product (id),
    occurred_on TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    unit_cost INTEGER NOT NULL CHECK (unit_cost >= 0),
    seq INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_purchase_seq ON purchase (seq);
CREATE INDEX IF NOT EXISTS ix_purchase_product_id_occurred_on
    ON purchase (product_id, occurred_on);

CREATE TABLE IF NOT EXISTS sale (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES product (id),
    marketplace TEXT NOT NULL CHECK (marketplace IN ('ozon', 'wb')),
    occurred_on TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    unit_price INTEGER NOT NULL CHECK (unit_price >= 0),
    seq INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_sale_seq ON sale (seq);
CREATE INDEX IF NOT EXISTS ix_sale_product_id_occurred_on ON sale (product_id, occurred_on);
CREATE INDEX IF NOT EXISTS ix_sale_occurred_on ON sale (occurred_on);

CREATE TABLE IF NOT EXISTS sale_expense (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sale (id),
    kind TEXT NOT NULL CHECK (kind IN ('commission', 'logistics', 'ads')),
    amount INTEGER NOT NULL CHECK (amount >= 0)
);

CREATE INDEX IF NOT EXISTS ix_sale_expense_sale_id ON sale_expense (sale_id);

CREATE TABLE IF NOT EXISTS cost_allocation (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sale (id),
    purchase_id INTEGER NOT NULL REFERENCES purchase (id),
    qty INTEGER NOT NULL CHECK (qty > 0),
    amount INTEGER NOT NULL CHECK (amount >= 0)
);

CREATE INDEX IF NOT EXISTS ix_cost_allocation_sale_id ON cost_allocation (sale_id);
CREATE INDEX IF NOT EXISTS ix_cost_allocation_purchase_id ON cost_allocation (purchase_id);

CREATE TABLE IF NOT EXISTS stock_return (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sale (id),
    occurred_on TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    seq INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_return_seq ON stock_return (seq);
CREATE INDEX IF NOT EXISTS ix_stock_return_sale_id ON stock_return (sale_id);

CREATE TABLE IF NOT EXISTS return_restoration (
    id INTEGER PRIMARY KEY,
    return_id INTEGER NOT NULL REFERENCES stock_return (id),
    sale_id INTEGER NOT NULL REFERENCES sale (id),
    purchase_id INTEGER NOT NULL REFERENCES purchase (id),
    qty INTEGER NOT NULL CHECK (qty > 0),
    amount INTEGER NOT NULL CHECK (amount >= 0)
);

CREATE INDEX IF NOT EXISTS ix_return_restoration_return_id ON return_restoration (return_id);
CREATE INDEX IF NOT EXISTS ix_return_restoration_purchase_id ON return_restoration (purchase_id);

CREATE TABLE IF NOT EXISTS import_message (
    id INTEGER PRIMARY KEY,
    marketplace TEXT NOT NULL CHECK (marketplace IN ('ozon', 'wb')),
    external_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    body TEXT NOT NULL,
    sale_id INTEGER REFERENCES sale (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_import_message_marketplace_external_id_revision
    ON import_message (marketplace, external_id, revision);
