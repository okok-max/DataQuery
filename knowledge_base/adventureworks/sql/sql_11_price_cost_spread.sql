SELECT productid, name, listprice, standardcost,
       listprice - standardcost AS list_price_cost_spread,
       (listprice - standardcost) / NULLIF(listprice, 0) AS spread_ratio
FROM production.product
WHERE finishedgoodsflag IS TRUE
ORDER BY productid;
