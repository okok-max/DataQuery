-- 统计 2024 年没有已发货订单的客户主数据数量
-- “没有”的范围限定为 2024 年已发货订单，不意味着从未下过任何订单。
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
