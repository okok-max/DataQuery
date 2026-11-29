SELECT DISTINCT ON (businessentityid)
       businessentityid, quotadate, salesquota
FROM sales.salespersonquotahistory
WHERE quotadate < DATE '2025-01-01'
ORDER BY businessentityid, quotadate DESC;
