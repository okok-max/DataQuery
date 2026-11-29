-- 查询每位销售人员在 2025-01-01 之前最近一次记录的配额
-- PostgreSQL DISTINCT ON；未生成不存在的季度，不将此记录默认当作 2024 年总目标。
SELECT DISTINCT ON (businessentityid)
       businessentityid, quotadate, salesquota
FROM sales.salespersonquotahistory
WHERE quotadate < DATE '2025-01-01'
ORDER BY businessentityid, quotadate DESC;
