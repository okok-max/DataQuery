# 关联路径、重复计算与 NULL 处理

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_16_join_rules`
- 类型：`business_rule`
- 业务域：`shared`
- 常见问法：关联、JOIN、重复金额、重复行、没有订单、空值、地址
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`, `sales.customer`, `person.person`, `person.businessentityaddress`, `person.address`, `humanresources.employeepayhistory`

## 常用路径与关系
| 路径 | 关联键 | 关系 |
|---|---|---|
| 销售订单 → 客户 | header.customerid = customer.customerid | 多对一 |
| 销售明细 → 销售订单 | detail.salesorderid = header.salesorderid | 多对一 |
| 销售订单 → 销售人员 | header.salespersonid = salesperson.businessentityid | 多对一，可缺失 |
| 客户 → 个人 | customer.personid = person.businessentityid | 多对一，可缺失 |
| 客户 → 门店 | customer.storeid = store.businessentityid | 多对一，可缺失 |
| 员工 → 姓名 | employee.businessentityid = person.businessentityid | 员工对应个人 |
| 人员/实体 → 地址 | businessentityid → businessentityaddress → addressid | 可能一对多 |
| 员工 → 薪酬历史 | businessentityid | 一对多，需按截点取记录 |

## 一对多关联的金额与人数
订单头关联明细后，订单头金额会按明细条数复制；先按业务目标选定粒度。
`SUM(DISTINCT subtotal)` 不是修复重复订单金额的方法，因为不同订单可能恰好金额相同。
需要订单金额时应在订单粒度聚合；需要产品金额时应使用明细计算公式。
“买过某产品的客户”可用 EXISTS，避免仅为筛选而放大客户行数。

## 地址与 NULL
不要使用不存在的 `person.person.addressid`。人员/实体地址走 businessentityaddress。
地址关联可能产生多行，需确认地址类型和日期；取最小 addressid 只能作为技术选行规则，不能称为默认住宅或首选地址。
LEFT JOIN 后 WHERE 右表非空条件会删除没有匹配记录的左表行；条件位置要与问题范围一致。
计数保留无匹配组时用 COUNT(右表主键)，不要让 COUNT(*) 把占位行计为真实订单。
NOT EXISTS 可用于明确的“没有匹配订单”问题；不要为保留全部记录的 FULL/LEFT JOIN 自动增加反向排除条件。

## SQL 示例与验证状态

### 统计 2024 年没有已发货订单的客户主数据数量

- SQL ID：`sql_16_no_orders`
- 结果粒度：整个客户范围汇总一行
- 技术验证：只读执行通过，返回 1 行；业务语义未由负责人批准
- 口径说明：“没有”的范围限定为 2024 年已发货订单，不意味着从未下过任何订单。

```sql
SELECT COUNT(*) AS customers_without_shipped_orders
FROM sales.customer c
WHERE NOT EXISTS (
    SELECT 1
    FROM sales.salesorderheader h
    WHERE h.customerid = c.customerid
      AND h.status = 5
      AND h.orderdate >= DATE '2024-01-01'
      AND h.orderdate < DATE '2025-01-01'
);
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
