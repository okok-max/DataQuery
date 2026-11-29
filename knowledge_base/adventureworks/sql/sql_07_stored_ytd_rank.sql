-- 按销售人员主表存储的 SalesYTD 对所有销售人员排名，并保留未分配地区者
-- 这是存储快照字段排行，不能标为系统当前年度的实时业绩排行。
SELECT s.businessentityid,
       p.firstname, p.lastname,
       t.name AS assigned_territory,
       s.salesytd AS stored_sales_ytd,
       RANK() OVER (ORDER BY s.salesytd DESC NULLS LAST) AS sales_rank
FROM sales.salesperson s
JOIN person.person p ON p.businessentityid = s.businessentityid
LEFT JOIN sales.salesterritory t ON t.territoryid = s.territoryid
ORDER BY sales_rank, s.businessentityid;
