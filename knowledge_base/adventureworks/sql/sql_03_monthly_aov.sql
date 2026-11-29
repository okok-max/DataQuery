-- 2024 年每月已发货订单数、购买客户数和平均每单商品金额是多少？
-- 平均订单金额使用订单头口径，不将购买客户数作为分母。
SELECT DATE_TRUNC('month', orderdate)::date AS month,
       COUNT(*) AS order_count,
       COUNT(DISTINCT customerid) AS purchasing_customer_count,
       SUM(subtotal) AS product_sales_amount,
       SUM(subtotal) / NULLIF(COUNT(*), 0) AS average_order_amount
FROM sales.salesorderheader
WHERE status = 5
  AND orderdate >= DATE '2024-01-01'
  AND orderdate < DATE '2025-01-01'
GROUP BY DATE_TRUNC('month', orderdate)::date
ORDER BY month;
