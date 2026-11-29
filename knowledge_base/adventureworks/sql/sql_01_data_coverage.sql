SELECT MIN(orderdate) AS first_order_date,
       MAX(orderdate) AS last_order_date,
       COUNT(*) AS order_count
FROM sales.salesorderheader;
