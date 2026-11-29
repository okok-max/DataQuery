# 订单数、购买客户数与客单价

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_03_order_count_aov`
- 类型：`metric_definition`
- 业务域：`sales`
- 常见问法：订单数、订单量、客户数、购买人数、客单价、平均订单金额、AOV
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`

## 统计粒度与公式
- 订单头 `sales.salesorderheader` 一行一个订单，主键为 `salesorderid`。
- 订单数：在已筛选的订单头上 `COUNT(*)`；如果已经关联明细，应先恢复订单粒度，或明确使用 `COUNT(DISTINCT salesorderid)`。
- 购买客户数：同一统计区间、同一订单状态范围内的 `COUNT(DISTINCT customerid)`。
- 商品金额口径的平均订单金额（AOV）：`SUM(subtotal) / NULLIF(COUNT(*), 0)`，在订单头上也可用 `AVG(subtotal)`。
- 每购买客户消费额：`SUM(subtotal) / NULLIF(COUNT(DISTINCT customerid), 0)`，与平均每单金额不同。
- 明细条数、购买商品数量与订单数分别是 `COUNT(*)`、`SUM(orderqty)`、去重订单数，不要混用。

## 汇总与空值规则
不能直接平均不同月份的客单价，应使用总金额除以总订单数重新计算。
零订单期间的平均订单金额未定义，保留 NULL；是否在界面显示 0 需要单独约定。
示例只返回存在已发货订单的月份；完整月份补零规则见“时间、币种与空值”条目。
“客单价”在不同业务里可能指每单或每客户；提问只写客单价时，应说明采用哪一种定义。

## SQL 示例与验证状态

### 2024 年每月已发货订单数、购买客户数和平均每单商品金额是多少？

- SQL ID：`sql_03_monthly_aov`
- 结果粒度：一行一个有订单的月份
- 技术验证：只读执行通过，返回 12 行；业务语义未由负责人批准
- 口径说明：平均订单金额使用订单头口径，不将购买客户数作为分母。

```sql
SELECT DATE_TRUNC('month', orderdate)::date AS month,
       COUNT(*) AS order_count,
       COUNT(DISTINCT customerid) AS purchasing_customer_count,
       SUM(subtotal) AS product_sales_amount,
       SUM(subtotal) / NULLIF(COUNT(*), 0) AS average_order_amount
FROM sales.salesorderheader
WHERE status = 5
  AND orderdate >= DATE '2024-01-01'
  AND orderdate < DATE '2025-01-01'
GROUP BY DATE_TRUNC('month', orderdate)::date
ORDER BY month;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
