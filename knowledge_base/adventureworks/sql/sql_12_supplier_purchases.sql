SELECT h.vendorid, v.name AS vendor_name,
       COUNT(*) AS completed_order_count,
       SUM(h.subtotal) AS purchase_product_amount,
       SUM(h.subtotal + h.taxamt + h.freight) AS purchase_order_total
FROM purchasing.purchaseorderheader h
JOIN purchasing.vendor v ON v.businessentityid = h.vendorid
WHERE h.status = 4
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY h.vendorid, v.name
ORDER BY purchase_product_amount DESC, h.vendorid;
