SELECT h.vendorid, v.name AS vendor_name,
       SUM(d.receivedqty) AS recorded_received_quantity,
       SUM(d.rejectedqty) AS recorded_rejected_quantity,
       SUM(d.receivedqty - d.rejectedqty) AS received_minus_rejected_quantity,
       100.0 * SUM(d.rejectedqty) / NULLIF(SUM(d.receivedqty), 0) AS rejection_percent
FROM purchasing.purchaseorderheader h
JOIN purchasing.purchaseorderdetail d ON d.purchaseorderid = h.purchaseorderid
JOIN purchasing.vendor v ON v.businessentityid = h.vendorid
WHERE h.status = 4
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY h.vendorid, v.name
ORDER BY h.vendorid;
