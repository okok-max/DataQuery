-- 查看可销售成品主表的标价、标准成本与价差
-- 只展示主表价差；输出字段和答案不得改称实际利润。
SELECT productid, name, listprice, standardcost,
       listprice - standardcost AS list_price_cost_spread,
       (listprice - standardcost) / NULLIF(listprice, 0) AS spread_ratio
FROM production.product
WHERE finishedgoodsflag IS TRUE
ORDER BY productid;
