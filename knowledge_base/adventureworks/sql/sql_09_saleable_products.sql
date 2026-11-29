-- 按示例边界约定，列出 2025-06-29 可销售的产品
-- 使用固定截点方便重现；停售日期边界和在售定义等待业务确认。
SELECT productid, productnumber, name, listprice, sellstartdate, sellenddate
FROM production.product
WHERE finishedgoodsflag IS TRUE
  AND sellstartdate <= DATE '2025-06-29'
  AND (sellenddate IS NULL OR sellenddate > DATE '2025-06-29')
  AND (discontinueddate IS NULL OR discontinueddate > DATE '2025-06-29')
ORDER BY productid;
