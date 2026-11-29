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
