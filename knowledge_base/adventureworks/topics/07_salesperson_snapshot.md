# 销售人员、年初至今字段与动态业绩

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_07_salesperson_snapshot`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：销售人员、销售员、年初至今、YTD、去年业绩、销售排行、佣金
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesperson`, `person.person`, `sales.salesterritory`, `sales.salesorderheader`

## 人员与字段
销售人员主键为 `salesperson.businessentityid`，它对应 employee/person 的 businessentityid。
`salesytd`、`saleslastyear` 是主表中存储的年度汇总字段；`salesquota` 是人员主表配额字段。
它们不随系统日期自动计算。样例库人员 modifieddate 和地区 modifieddate 分属不同历史区间，不能用这些修改时间推导统一的业绩基准年。
用户明确要求源表 SalesYTD 时可直接读取；用户要求某自然年度实际订单业绩时，应按订单日期汇总 subtotal。
`salesytd / saleslastyear` 不是“2025 年同比”的通用公式，除非已确认这两个字段对应的年份和口径。

## 空地区与人员范围
本地销售人员 17 人，其中 3 人未分配地区。展示全部销售人员时，地区关联用 LEFT JOIN。
全体人员统一排名不需要 PARTITION BY；只有“每个地区内部排名”才按地区分区。
RANK 并列保留相同名次；ROW_NUMBER 会区分每行；NTILE 分配行数近似均匀分组，其并列拆分需稳定排序。

## 不应自动推导的指标
`bonus`、`commissionpct` 不能在未确认结算规则时直接生成应付奖金或佣金金额。
没有 salespersonid 的订单不能凭客户当前负责人自动认领；需要明确历史业绩归属规则。

## SQL 示例与验证状态

### 按销售人员主表存储的 SalesYTD 对所有销售人员排名，并保留未分配地区者

- SQL ID：`sql_07_stored_ytd_rank`
- 结果粒度：一行一个销售人员
- 技术验证：只读执行通过，返回 17 行；业务语义未由负责人批准
- 口径说明：这是存储快照字段排行，不能标为系统当前年度的实时业绩排行。

```sql
SELECT s.businessentityid,
       p.firstname, p.lastname,
       t.name AS assigned_territory,
       s.salesytd AS stored_sales_ytd,
       RANK() OVER (ORDER BY s.salesytd DESC NULLS LAST) AS sales_rank
FROM sales.salesperson s
JOIN person.person p ON p.businessentityid = s.businessentityid
LEFT JOIN sales.salesterritory t ON t.territoryid = s.territoryid
ORDER BY sales_rank, s.businessentityid;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
