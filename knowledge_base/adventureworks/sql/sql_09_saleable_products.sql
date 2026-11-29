SELECT productid, productnumber, name, listprice, sellstartdate, sellenddate
FROM production.product
WHERE finishedgoodsflag IS TRUE
  AND sellstartdate <= DATE '2025-06-29'
  AND (sellenddate IS NULL OR sellenddate > DATE '2025-06-29')
  AND (discontinueddate IS NULL OR discontinueddate > DATE '2025-06-29')
ORDER BY productid;
