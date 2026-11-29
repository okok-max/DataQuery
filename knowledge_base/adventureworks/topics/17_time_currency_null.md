# 时间、币种、完整月份与缺失值约定

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_17_time_currency_null`
- 类型：`business_rule`
- 业务域：`shared`
- 常见问法：去年、最近一年、同比、环比、完整月份、币种、汇率、缺失值、补零
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.currencyrate`, `sales.salesperson`, `sales.salesterritory`

## 时间约定草案
自然年使用 `[当年1月1日, 次年1月1日)`；月份使用 `[当月1日, 下月1日)`，避免漏掉结束日带时间的订单。
“去年”按实际查询日期的上一个自然年；“最近12个月”与“最近365天”并不完全相同，应说明起止点。
orderdate、shipdate、duedate、modifieddate 分别表示不同事件或属性，不混用。
本地订单时间为 timestamp without time zone，业务时区没有从字段类型中得到确认；不能自动套用 UTC 或北京时间换算。
数据覆盖截至 2025 年不意味着查询日仍在 2025 年；无法覆盖所问期间时应说明范围。

## 同比与环比
同比需要相同日历期间，环比需要相邻期间。2025 年样例只到 6 月，不能把它与完整 2024 年直接作全年同比。
若使用截至某日的年内累计，应将去年期间截到可比较的同一日期范围，并明确闰年、时区和截止时刻规则。
LAG 的上一行只表示上一条记录；缺失月份时先生成日历，再比较相邻月份。

## 缺失与补零
订单数、销量、金额在“确认无匹配记录”的完整月份报表中可约定补零；样例缺失整个时间段时不应断言真实业务为零。
平均值、比率在分母为零时用 NULL，使用 NULLIF 防止除零。
地区缺失用单独组保留；不要把 NULL 地区自动分配给某人员地区。
下例固定 2024 年生成 12 个月，补零只是报表展示约定。

## 币种约定待确认
currencyrate 记录 fromcurrencycode、tocurrencycode、averagerate、endofdayrate；有这些字段并不自动说明某个金额字段的记账币种。
本资料不声称订单金额都是人民币或美元，不按单个比率擅自乘除换算。
外币报表需确认源币种、目标币种、汇率方向、日期、取平均还是期末汇率和无汇率时的处理。

## SQL 示例与验证状态

### 2024 年每月已发货订单数和商品销售额，显示完整 12 个月

- SQL ID：`sql_17_complete_months`
- 结果粒度：一行一个自然月，始终为 12 行
- 技术验证：只读执行通过，返回 12 行；业务语义未由负责人批准
- 口径说明：月份表独立生成，时间范围固定；补零不代表当前年份具有完整数据。

```sql
WITH months AS (
    SELECT GENERATE_SERIES(TIMESTAMP '2024-01-01', TIMESTAMP '2024-12-01', INTERVAL '1 month')::date AS month
), monthly AS (
    SELECT DATE_TRUNC('month', orderdate)::date AS month,
           COUNT(*) AS order_count, SUM(subtotal) AS product_sales_amount
    FROM sales.salesorderheader
    WHERE status = 5
      AND orderdate >= DATE '2024-01-01'
      AND orderdate < DATE '2025-01-01'
    GROUP BY DATE_TRUNC('month', orderdate)::date
)
SELECT m.month, COALESCE(s.order_count, 0) AS order_count,
       COALESCE(s.product_sales_amount, 0) AS product_sales_amount
FROM months m
LEFT JOIN monthly s ON s.month = m.month
ORDER BY m.month;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
