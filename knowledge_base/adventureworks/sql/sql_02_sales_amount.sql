-- 2024 年已发货订单的商品金额、税费、运费和应收总额分别是多少？
-- 商品金额和应收总额分别输出，不将两者混称为同一指标。
SELECT COUNT(*) AS shipped_order_count,
       SUM(subtotal) AS product_sales_amount,
       SUM(taxamt) AS tax_amount,
       SUM(freight) AS freight_amount,
       SUM(totaldue) AS order_total_due
FROM sales.salesorderheader
WHERE status = 5
  AND orderdate >= DATE '2024-01-01'
  AND orderdate < DATE '2025-01-01';
