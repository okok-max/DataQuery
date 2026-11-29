-- 2024 年各订单销售地区的已发货商品销售额和订单数是多少？
-- 不连接销售明细，因此订单数与头表金额不被放大。
SELECT h.territoryid,
       COALESCE(t.name, '未分配地区') AS territory_name,
       COUNT(*) AS order_count,
       SUM(h.subtotal) AS product_sales_amount
FROM sales.salesorderheader h
LEFT JOIN sales.salesterritory t ON t.territoryid = h.territoryid
WHERE h.status = 5
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY h.territoryid, t.name
ORDER BY product_sales_amount DESC, h.territoryid NULLS LAST;
