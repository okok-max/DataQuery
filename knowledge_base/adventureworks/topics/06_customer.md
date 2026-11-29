# 客户主数据、购买客户与门店关联

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_06_customer`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：客户、个人客户、门店客户、客户消费、未下单客户、客户名称
- 审核状态：待业务负责人确认
- 涉及表：`sales.customer`, `sales.store`, `person.person`, `sales.salesorderheader`

## 实体与关联
客户标识为 `sales.customer.customerid`，订单通过 `salesorderheader.customerid` 关联它。
`customer.personid` 关联 `person.person.businessentityid`，`customer.storeid` 关联 `sales.store.businessentityid`。
不能把 customerid 当成 businessentityid，直接关联 person.person。

## 本地观察与分类限制
客户表 19,820 行：仅 personid 有值 18,484 行；仅 storeid 有值 701 行；两者都有值 635 行。
因此“有 personid”和“有 storeid”是可重叠集合，两个数量不能直接相加作为不重复客户总数。
如果需要互斥类型，可提议“storeid 非空优先归入门店关联客户”，但必须明确这是新约定，等待业务确认。
展示名称可提议门店名优先、否则拼接个人姓名；展示规则不改变客户唯一标识。

## 客户数量口径
主数据客户数统计 customer 表；期间购买客户数统计期间订单里的去重 customerid。
如果要列出未购买客户，用 NOT EXISTS，或对预聚合订单结果 LEFT JOIN 后判断无匹配。
客户和姓名关联使用 LEFT JOIN，避免只有门店记录的客户被 INNER JOIN 个人表误删。
本资料不定义活跃客户、流失客户、会员或客户生命周期价值；这些术语需要另行确认周期和算法。

## SQL 示例与验证状态

### 2024 年已发货商品销售额最高的 20 个客户，保留客户主数据并显示名称

- SQL ID：`sql_06_customer_value`
- 结果粒度：一行一个客户；显示前 20 个
- 技术验证：只读执行通过，返回 20 行；业务语义未由负责人批准
- 口径说明：本查询将没有匹配订单的主数据客户金额显示为 0；命名采用门店优先的示例约定。

```sql
WITH spend AS (
    SELECT customerid, COUNT(*) AS order_count, SUM(subtotal) AS product_sales_amount
    FROM sales.salesorderheader
    WHERE status = 5
      AND orderdate >= DATE '2024-01-01'
      AND orderdate < DATE '2025-01-01'
    GROUP BY customerid
)
SELECT c.customerid,
       COALESCE(s.name, NULLIF(CONCAT_WS(' ', p.firstname, p.lastname), ''), '未提供名称') AS display_name,
       COALESCE(v.order_count, 0) AS order_count,
       COALESCE(v.product_sales_amount, 0) AS product_sales_amount
FROM sales.customer c
LEFT JOIN spend v ON v.customerid = c.customerid
LEFT JOIN sales.store s ON s.businessentityid = c.storeid
LEFT JOIN person.person p ON p.businessentityid = c.personid
ORDER BY product_sales_amount DESC, c.customerid
LIMIT 20;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
