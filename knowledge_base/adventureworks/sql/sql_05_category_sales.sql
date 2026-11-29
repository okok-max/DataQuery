-- 2024 年已发货商品按大分类汇总销量、折后销售额和加权成交单价
-- 按明细公式计算折后金额，不使用头表 subtotal 分摊。
SELECT c.productcategoryid,
       COALESCE(c.name, '未分类') AS category_name,
       SUM(d.orderqty) AS units_sold,
       SUM(d.unitprice * (1 - d.unitpricediscount) * d.orderqty) AS product_sales_amount,
       SUM(d.unitprice * (1 - d.unitpricediscount) * d.orderqty)
           / NULLIF(SUM(d.orderqty), 0) AS weighted_unit_price
FROM sales.salesorderdetail d
JOIN sales.salesorderheader h ON h.salesorderid = d.salesorderid
JOIN production.product p ON p.productid = d.productid
LEFT JOIN production.productsubcategory sc ON sc.productsubcategoryid = p.productsubcategoryid
LEFT JOIN production.productcategory c ON c.productcategoryid = sc.productcategoryid
WHERE h.status = 5
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY c.productcategoryid, c.name
ORDER BY product_sales_amount DESC, c.productcategoryid NULLS LAST;
