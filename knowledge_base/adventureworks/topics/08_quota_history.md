# 销售配额历史、最近记录与比较周期

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_08_quota_history`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：销售目标、配额、quota、上一期、下一期、配额完成率
- 审核状态：待业务负责人确认
- 涉及表：`sales.salespersonquotahistory`, `sales.salesperson`, `sales.salesorderheader`

## 记录含义与粒度
`sales.salespersonquotahistory` 主键为 `(businessentityid, quotadate)`，一行表示某人员在某配额日期的记录。
不能仅凭日期列假定每个自然季度都有一条，也不能将配额历史的全部记录默认相加解释为年度目标。
主表 salesperson.salesquota 与历史 salesquota 的更新规则，需要业务确认后再选用。

## 时间比较
“上一条记录”用 `LAG`，按人员 PARTITION BY、按 quotadate 排序。
“上一季度”“上一年同季度”要求匹配日历周期，遇到缺期不能直接用 LAG 的上一条冒充。
对历史记录先过滤年份再使用 LAG，会失去过滤区间之前的上一条；是否允许跨年度比较要先明确。
首条记录无上一期时，默认 NULL；显示 0 属于展示约定。

## 完成率待确认
目标期限、实际销售金额口径、人员归属、是否含税及汇率必须对齐后，才能计算“实际/目标”。
下面的 SQL 只回答截点之前最近一条配额记录，不把它命名为已确认的年度目标。

## SQL 示例与验证状态

### 查询每位销售人员在 2025-01-01 之前最近一次记录的配额

- SQL ID：`sql_08_latest_quota`
- 结果粒度：一行一个有历史配额的销售人员
- 技术验证：只读执行通过，返回 17 行；业务语义未由负责人批准
- 口径说明：PostgreSQL DISTINCT ON；未生成不存在的季度，不将此记录默认当作 2024 年总目标。

```sql
SELECT DISTINCT ON (businessentityid)
       businessentityid, quotadate, salesquota
FROM sales.salespersonquotahistory
WHERE quotadate < DATE '2025-01-01'
ORDER BY businessentityid, quotadate DESC;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
