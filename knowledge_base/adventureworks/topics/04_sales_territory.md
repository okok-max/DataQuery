# 订单销售地区与地区销售额

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_04_sales_territory`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：地区销售额、区域业绩、销售区域、国家地区、territory
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesterritory`, `sales.customer`, `sales.salesperson`

## 三种地区字段
- `salesorderheader.territoryid`：订单记录的销售地区，地区销售汇总优先明确使用该字段。
- `customer.territoryid`：客户记录的地区。
- `salesperson.territoryid`：销售人员当前分配地区。
这三个地区不能随意替换；按客户地区、人员当前地区、订单地区统计会回答不同问题。

## 关联与粒度
`sales.salesorderheader.territoryid = sales.salesterritory.territoryid` 是多对一关联。
输出按 `territoryid` 和地区名称一起分组，避免仅凭相同名称合并不同对象。
使用 LEFT JOIN 可保留地区缺失的订单；示例将这类结果明确标成“未分配地区”。
`countryregioncode` 是国家或地区编码；`"group"` 是地区分组字段，引用时必须加双引号。

## 需要业务确认
地区归属依据；未分配地区是否保留；历史订单是否应使用历史归属。
示例按订单记录的地区汇总，不用人员当前地区回写历史订单。

## SQL 示例与验证状态

### 2024 年各订单销售地区的已发货商品销售额和订单数是多少？

- SQL ID：`sql_04_territory_sales`
- 结果粒度：一行一个订单地区，含未分配组
- 技术验证：只读执行通过，返回 10 行；业务语义未由负责人批准
- 口径说明：不连接销售明细，因此订单数与头表金额不被放大。

```sql
SELECT h.territoryid,
       COALESCE(t.name, '未分配地区') AS territory_name,
       COUNT(*) AS order_count,
       SUM(h.subtotal) AS product_sales_amount
FROM sales.salesorderheader h
LEFT JOIN sales.salesterritory t ON t.territoryid = h.territoryid
WHERE h.status = 5
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY h.territoryid, t.name
ORDER BY product_sales_amount DESC, h.territoryid NULLS LAST;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
