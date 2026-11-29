# 产品主数据、在售条件与当前价格

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_09_product_master`
- 类型：`business_rule`
- 业务域：`production`
- 常见问法：产品、在售商品、停售、商品价格、产品线、产品分类
- 审核状态：待业务负责人确认
- 涉及表：`production.product`, `production.productsubcategory`, `production.productcategory`

## 标识与属性
产品唯一标识为 productid；productnumber 为产品编号，name 为显示名称。
finishedgoodsflag 为可销售成品标志；makeflag 区分外购与内部制造，不能拿 makeflag 判断是否在售。
listprice 是产品主表标价，standardcost 是主表标准成本；历史订单实际单价读取 salesorderdetail.unitprice。
产品线：R 公路、M 山地、T 旅行、S 标准；class 为 H/M/L，style 为 W/M/U，字母 M 在不同字段含义不同。

## 在售判定草案
若要按日期判断在售，可提议同时满足：finishedgoodsflag IS TRUE、sellstartdate 不为空且不晚于截点，sellenddate 和 discontinueddate 均未到达。
以下示例把 sellenddate/discontinueddate 当作停止销售的起点，即截点当天不再在售；这属于边界约定，需要业务确认。
仅有 sellstartdate 不为空，不足以证明查询日仍然在售。
在售不等于有库存，有库存也不等于可对客户销售。
历史销售额统计应保留历史成交产品，不按当前在售条件回删历史订单。

## SQL 示例与验证状态

### 按示例边界约定，列出 2025-06-29 可销售的产品

- SQL ID：`sql_09_saleable_products`
- 结果粒度：一行一个产品
- 技术验证：只读执行通过，返回 197 行；业务语义未由负责人批准
- 口径说明：使用固定截点方便重现；停售日期边界和在售定义等待业务确认。

```sql
SELECT productid, productnumber, name, listprice, sellstartdate, sellenddate
FROM production.product
WHERE finishedgoodsflag IS TRUE
  AND sellstartdate <= DATE '2025-06-29'
  AND (sellenddate IS NULL OR sellenddate > DATE '2025-06-29')
  AND (discontinueddate IS NULL OR discontinueddate > DATE '2025-06-29')
ORDER BY productid;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
