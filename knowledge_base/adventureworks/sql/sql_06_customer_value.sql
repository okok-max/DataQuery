-- 2024 年已发货商品销售额最高的 20 个客户，保留客户主数据并显示名称
-- 本查询将没有匹配订单的主数据客户金额显示为 0；命名采用门店优先的示例约定。
WITH spend AS (
    SELECT customerid, COUNT(*) AS order_count, SUM(subtotal) AS product_sales_amount
    FROM sales.salesorderheader
    WHERE status = 5
      AND orderdate >= DATE '2024-01-01'
      AND orderdate < DATE '2025-01-01'
    GROUP BY customerid
)
SELECT c.customerid,
       COALESCE(s.name, NULLIF(CONCAT_WS(' ', p.firstname, p.lastname), ''), '未提供名称') AS display_name,
       COALESCE(v.order_count, 0) AS order_count,
       COALESCE(v.product_sales_amount, 0) AS product_sales_amount
FROM sales.customer c
LEFT JOIN spend v ON v.customerid = c.customerid
LEFT JOIN sales.store s ON s.businessentityid = c.storeid
LEFT JOIN person.person p ON p.businessentityid = c.personid
ORDER BY product_sales_amount DESC, c.customerid
LIMIT 20;
