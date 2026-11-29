-- 核对销售订单数据的日期范围和行数
-- 用于数据覆盖检查，不等同于查询所需年度的完整性证明。
SELECT MIN(orderdate) AS first_order_date,
       MAX(orderdate) AS last_order_date,
       COUNT(*) AS order_count
FROM sales.salesorderheader;
