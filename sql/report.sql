-- Суммы для отчёта. Прибыль считается в коде одной функцией, чтобы формула не разъехалась.
-- Себестоимость берётся из уже сохранённых списаний, а не из поступлений внутри периода.

-- name: sales
SELECT
    s.id AS sale_id,
    s.product_id,
    p.name AS product_name,
    s.marketplace,
    s.occurred_on,
    s.qty,
    s.unit_price,
    s.seq,
    COALESCE(returned.qty, 0) AS returned_qty,
    COALESCE(allocated.amount, 0) AS allocated,
    COALESCE(restored.amount, 0) AS restored,
    COALESCE(commission.amount, 0) AS commission,
    COALESCE(logistics.amount, 0) AS logistics,
    COALESCE(ads.amount, 0) AS ads
FROM sale AS s
JOIN product AS p ON p.id = s.product_id
LEFT JOIN (
    SELECT sale_id, SUM(qty) AS qty
    FROM stock_return
    WHERE occurred_on <= :date_to
    GROUP BY sale_id
) AS returned ON returned.sale_id = s.id
LEFT JOIN (
    SELECT sale_id, SUM(amount) AS amount
    FROM cost_allocation
    GROUP BY sale_id
) AS allocated ON allocated.sale_id = s.id
LEFT JOIN (
    SELECT rr.sale_id, SUM(rr.amount) AS amount
    FROM return_restoration AS rr
    JOIN stock_return AS r ON r.id = rr.return_id
    WHERE r.occurred_on <= :date_to
    GROUP BY rr.sale_id
) AS restored ON restored.sale_id = s.id
LEFT JOIN (
    SELECT sale_id, SUM(amount) AS amount
    FROM sale_expense
    WHERE kind = 'commission'
    GROUP BY sale_id
) AS commission ON commission.sale_id = s.id
LEFT JOIN (
    SELECT sale_id, SUM(amount) AS amount
    FROM sale_expense
    WHERE kind = 'logistics'
    GROUP BY sale_id
) AS logistics ON logistics.sale_id = s.id
LEFT JOIN (
    SELECT sale_id, SUM(amount) AS amount
    FROM sale_expense
    WHERE kind = 'ads'
    GROUP BY sale_id
) AS ads ON ads.sale_id = s.id
WHERE s.occurred_on >= :date_from AND s.occurred_on <= :date_to
ORDER BY s.occurred_on, s.seq;

-- name: stock
SELECT
    p.name AS product_name,
    SUM(layer.left_qty) AS qty,
    SUM(layer.left_qty * layer.unit_cost) AS amount
FROM (
    SELECT
        pu.product_id,
        pu.unit_cost,
        pu.qty
            - COALESCE(used.qty, 0)
            + COALESCE(back.qty, 0) AS left_qty
    FROM purchase AS pu
    LEFT JOIN (
        SELECT a.purchase_id, SUM(a.qty) AS qty
        FROM cost_allocation AS a
        JOIN sale AS s ON s.id = a.sale_id
        WHERE s.occurred_on <= :date_to
        GROUP BY a.purchase_id
    ) AS used ON used.purchase_id = pu.id
    LEFT JOIN (
        SELECT rr.purchase_id, SUM(rr.qty) AS qty
        FROM return_restoration AS rr
        JOIN stock_return AS r ON r.id = rr.return_id
        WHERE r.occurred_on <= :date_to
        GROUP BY rr.purchase_id
    ) AS back ON back.purchase_id = pu.id
    WHERE pu.occurred_on <= :date_to
) AS layer
JOIN product AS p ON p.id = layer.product_id
WHERE layer.left_qty > 0
GROUP BY p.id, p.name
ORDER BY p.name;

-- name: purchases
SELECT
    pu.occurred_on,
    p.name AS product_name,
    pu.qty,
    pu.unit_cost,
    pu.qty * pu.unit_cost AS amount
FROM purchase AS pu
JOIN product AS p ON p.id = pu.product_id
WHERE pu.occurred_on <= :date_to
ORDER BY pu.occurred_on, pu.seq;

-- name: layers
SELECT pu.occurred_on, a.qty, pu.unit_cost, a.amount
FROM cost_allocation AS a
JOIN purchase AS pu ON pu.id = a.purchase_id
WHERE a.sale_id = :sale_id
ORDER BY pu.occurred_on, pu.seq;

-- name: restorations
SELECT pu.occurred_on, rr.qty, pu.unit_cost, rr.amount
FROM return_restoration AS rr
JOIN purchase AS pu ON pu.id = rr.purchase_id
WHERE rr.sale_id = :sale_id
ORDER BY pu.occurred_on, pu.seq;
