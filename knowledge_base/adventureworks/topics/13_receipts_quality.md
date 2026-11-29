# 采购接收数量、拒收数量与加权拒收比例

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_13_receipts_quality`
- 类型：`metric_definition`
- 业务域：`purchasing`
- 常见问法：收货、入库、拒收率、质检、合格数量、收到货物
- 审核状态：待业务负责人确认
- 涉及表：`purchasing.purchaseorderdetail`, `purchasing.purchaseorderheader`, `purchasing.vendor`

## 数量与比例
采购明细 receivedqty 为记录的接收数量，rejectedqty 为检验拒收数量。
派生接收减拒收数量：`receivedqty - rejectedqty`，本地没有 stockedqty 列；不额外推断仓库库存已经变化。
加权拒收比例：`SUM(rejectedqty) / NULLIF(SUM(receivedqty), 0)`。
拒收比例不是逐行拒收比例的简单平均；展示百分数时乘以 100，必须注明单位。
接收数量合计为 0 时比例保留 NULL，表示不可计算。

## 时间与范围限制
当前资料没有确认逐次收货的真实事件时间。
以下 SQL 统计的是“2024 年下单且当前状态已完成的采购订单明细中，累计记录的接收/拒收数量”。
不能把结果简称为“2024 年实际收货数量”或“2024 年实际入库数量”。
本地观察未发现 rejectedqty > receivedqty，不代表未来数据不会出现需核对记录。

## SQL 示例与验证状态

### 按供应商汇总 2024 年下单的已完成采购订单明细累计接收量和加权拒收百分比

- SQL ID：`sql_13_receipt_quality`
- 结果粒度：一行一个供应商
- 技术验证：只读执行通过，返回 79 行；业务语义未由负责人批准
- 口径说明：这里按采购下单年筛选；不声称有实际收货事件时间。

```sql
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
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
