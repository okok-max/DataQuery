SELECT COUNT(*) AS customers_without_shipped_orders
FROM sales.customer c
WHERE NOT EXISTS (
    SELECT 1
    FROM sales.salesorderheader h
    WHERE h.customerid = c.customerid
      AND h.status = 5
      AND h.orderdate >= DATE '2024-01-01'
      AND h.orderdate < DATE '2025-01-01'
);
