# 数据库范围、版本差异与数据覆盖

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_01_environment`
- 类型：`environment`
- 业务域：`shared`
- 常见问法：AdventureWorks、数据库版本、没有linetotal、没有数据、数据年份
- 审核状态：环境事实，随导入数据变化复核
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`, `purchasing.purchaseorderheader`, `purchasing.purchaseorderdetail`, `production.workorder`

## 适用环境
本资料适用于当前 `adventureworks` PostgreSQL 导入库，使用小写 schema、表名和字段名。
业务 schema 为 `sales`、`person`、`production`、`purchasing`、`humanresources`，本次共核对 68 张业务表。
不能仅凭结构判断导入包的具体版本；不把当前 PostgreSQL 导入库称为官方原生 PostgreSQL 发行版。
Microsoft 原版脚本采用 SQL Server 语法，复制教程 SQL 前必须核对本地结构。

## 已核实的导入差异
- `sales.salesorderdetail` 没有 `linetotal`，请计算 `unitprice * (1 - unitpricediscount) * orderqty`。
- `purchasing.purchaseorderdetail` 没有 `linetotal`、`stockedqty`，分别计算 `unitprice * orderqty`、`receivedqty - rejectedqty`。
- `purchasing.purchaseorderheader` 没有 `totaldue`，需要时计算 `subtotal + taxamt + freight`。
- `production.workorder` 没有 `stockedqty`，原版派生数量可用 `orderqty - scrappedqty` 表示；不能自动解释为实际完工数量。
- 存在本地列注释引用原版已缺失计算列、或写错被引用字段名称的情况。实际列与外键约束优先于注释。
- 布尔型域字段使用 `TRUE/FALSE`，例如 `onlineorderflag IS TRUE`；不要直接套用 SQL Server 的 `= 1`。
- `sales.salesterritory` 的 `group` 是关键字形字段，引用时写 `t."group"`。

## 2026-10-16 核对到的数据覆盖
| 数据 | 最早日期 | 最晚日期 | 记录数 |
|---|---|---|---:|
| 销售订单 orderdate | 2022-05-30 | 2025-06-29 | 31,465 |
| 采购订单 orderdate | 2022-04-15 | 2025-09-21 | 4,012 |
| 销售配额 quotadate | 2022-05-30 | 2025-02-28 | 163 |

这些是本地样例快照观察值，不是动态承诺。2022 年销售数据从 5 月开始，2025 年销售数据截至 6 月。
2024 年销售记录覆盖 1 月 1 日到 12 月 31 日，因此示例通常固定查询 2024 年。
相对时间必须按实际查询日解释；查询当前年份为空时，不得偷偷改成 2024 年，也不能断言真实业务销售额为零。

## SQL 示例与验证状态

### 核对销售订单数据的日期范围和行数

- SQL ID：`sql_01_data_coverage`
- 结果粒度：整个数据集一行
- 技术验证：只读执行通过，返回 1 行；业务语义未由负责人批准
- 口径说明：用于数据覆盖检查，不等同于查询所需年度的完整性证明。

```sql
SELECT MIN(orderdate) AS first_order_date,
       MAX(orderdate) AS last_order_date,
       COUNT(*) AS order_count
FROM sales.salesorderheader;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
