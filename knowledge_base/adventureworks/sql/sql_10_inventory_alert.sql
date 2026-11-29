WITH stock AS (
    SELECT productid, SUM(quantity) AS recorded_quantity, COUNT(*) AS location_count
    FROM production.productinventory
    GROUP BY productid
)
SELECT p.productid, p.name, s.recorded_quantity, s.location_count,
       p.reorderpoint, p.safetystocklevel
FROM production.product p
JOIN stock s ON s.productid = p.productid
WHERE s.recorded_quantity <= p.reorderpoint
ORDER BY s.recorded_quantity, p.productid;
