SELECT COUNT(*) AS shipped_order_count,
       SUM(subtotal) AS product_sales_amount,
       SUM(taxamt) AS tax_amount,
       SUM(freight) AS freight_amount,
       SUM(totaldue) AS order_total_due
FROM sales.salesorderheader
WHERE status = 5
  AND orderdate >= DATE '2024-01-01'
  AND orderdate < DATE '2025-01-01';
