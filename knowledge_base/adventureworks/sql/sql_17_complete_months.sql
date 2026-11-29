-- 2024 年每月已发货订单数和商品销售额，显示完整 12 个月
-- 月份表独立生成，时间范围固定；补零不代表当前年份具有完整数据。
WITH months AS (
    SELECT GENERATE_SERIES(TIMESTAMP '2024-01-01', TIMESTAMP '2024-12-01', INTERVAL '1 month')::date AS month
), monthly AS (
    SELECT DATE_TRUNC('month', orderdate)::date AS month,
           COUNT(*) AS order_count, SUM(subtotal) AS product_sales_amount
    FROM sales.salesorderheader
    WHERE status = 5
      AND orderdate >= DATE '2024-01-01'
      AND orderdate < DATE '2025-01-01'
    GROUP BY DATE_TRUNC('month', orderdate)::date
)
SELECT m.month, COALESCE(s.order_count, 0) AS order_count,
       COALESCE(s.product_sales_amount, 0) AS product_sales_amount
FROM months m
LEFT JOIN monthly s ON s.month = m.month
ORDER BY m.month;
