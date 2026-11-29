# 库存快照、库位汇总与补货阈值

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_10_inventory`
- 类型：`metric_definition`
- 业务域：`production`
- 常见问法：库存、缺货、安全库存、补货点、仓库、库存预警
- 审核状态：待业务负责人确认
- 涉及表：`production.productinventory`, `production.product`, `production.location`

## 统计粒度与公式
productinventory 主键是 `(productid, locationid)`，一行一个产品在一个库存位置的记录。
产品总记录库存 = 按 productid 汇总 `SUM(quantity)`，不能仅取某一库位的 quantity。
本地 1,069 条库存记录覆盖 432 个不同产品；这些是样例快照数量，不是持续更新的监控指标。
没有库存记录表示“未记录库存”，与已有记录且 quantity=0 不同；本资料不自动将缺失记录解释为缺货。

## 阈值解释
product.safetystocklevel 为安全库存水平；reorderpoint 为补货触发阈值；两个字段用途不同。
本示例提议“已记录库存小于等于 reorderpoint”作为预警条件，但不自动生成采购或生产任务。
库位是否纳入可用库存、预留/在途/损坏库存如何扣除，当前表不足以自动确认。
本表提供当前样例快照，不能仅靠 modifieddate 还原任意历史日期的库存，也不直接证明可承诺库存。

## SQL 示例与验证状态

### 列出有库存记录且总数量不高于补货点的产品

- SQL ID：`sql_10_inventory_alert`
- 结果粒度：一行一个有记录且达到示例阈值的产品
- 技术验证：只读执行通过，返回 8 行；业务语义未由负责人批准
- 口径说明：INNER JOIN 仅保留有库存记录的产品；没有记录的产品不被误报为数量零。

```sql
WITH stock AS (
    SELECT productid, SUM(quantity) AS recorded_quantity, COUNT(*) AS location_count
    FROM production.productinventory
    GROUP BY productid
)
SELECT p.productid, p.name, s.recorded_quantity, s.location_count,
       p.reorderpoint, p.safetystocklevel
FROM production.product p
JOIN stock s ON s.productid = p.productid
WHERE s.recorded_quantity <= p.reorderpoint
ORDER BY s.recorded_quantity, p.productid;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
