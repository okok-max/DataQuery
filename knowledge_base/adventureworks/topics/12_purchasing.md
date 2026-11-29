# 采购订单金额、完成状态与供应商

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_12_purchasing`
- 类型：`metric_definition`
- 业务域：`purchasing`
- 常见问法：采购额、采购金额、供应商、采购订单、采购应付、供应商排行
- 审核状态：待业务负责人确认
- 涉及表：`purchasing.purchaseorderheader`, `purchasing.purchaseorderdetail`, `purchasing.vendor`

## 实体与金额
采购订单头主键 purchaseorderid；明细主键 `(purchaseorderid, purchaseorderdetailid)`。
头表 vendorid 关联 vendor.businessentityid；不要将 vendorid 当成 productid 或 customerid。
- 采购商品订单金额：头表 `SUM(subtotal)`。
- 含税运采购订单总额：`SUM(subtotal + taxamt + freight)`，本地没有头表 totaldue。
- 采购明细商品金额：`unitprice * orderqty`，本地没有明细 linetotal。
本地 4,012 张采购订单的明细金额与头表 subtotal 在 0.01 容差内均一致。
这些金额是订单口径，不证明已经支付，也不直接代表已接收或已入库商品价值。

## 状态与日期
采购状态：1 待处理、2 已批准、3 已拒绝、4 已完成。不要与销售订单的状态码互换。
示例明确统计状态 4 的已完成采购订单，以头表 orderdate 归属年度。
purchaseorderheader.shipdate 注释含义为供应商预计发运日期，不能当作真实收货日期或付款日期。

## 供应商字段
vendor.activeflag 为当前是否使用的标志；历史采购统计不应默认剔除当前已停用供应商。
preferredvendorstatus 表示供应商偏好；creditrating 取 1 到 5，较小值对应较优评级，不能反向排序解读。

## SQL 示例与验证状态

### 按供应商汇总 2024 年下单且状态为已完成的采购订单金额

- SQL ID：`sql_12_supplier_purchases`
- 结果粒度：一行一个供应商
- 技术验证：只读执行通过，返回 79 行；业务语义未由负责人批准
- 口径说明：以采购下单日期归属年度，不标注为年度已付款或年度实际入库金额。

```sql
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
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
