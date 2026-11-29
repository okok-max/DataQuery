# 商品销量、折后销售额与分类销售

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_05_product_sales`
- 类型：`metric_definition`
- 业务域：`sales`
- 常见问法：商品销量、产品销售额、销售数量、商品分类、折扣、产品排行
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`, `production.product`, `production.productsubcategory`, `production.productcategory`

## 数据来源与公式
销售明细主键为 `(salesorderid, salesorderdetailid)`，同一产品可以出现在许多明细行中。
- 销量：`SUM(d.orderqty)`；单位是件/源数据数量单位，不是明细条数。
- 商品折后销售额：`SUM(d.unitprice * (1 - d.unitpricediscount) * d.orderqty)`。
- 商品平均成交单价：折后销售额 / `NULLIF(SUM(orderqty), 0)`，是数量加权平均值。
- 该商品涉及订单数：`COUNT(DISTINCT d.salesorderid)`。
本地没有 `d.linetotal`。产品主表 `listprice` 不是历史订单成交单价。

## 关联路径
明细 → 订单头：`d.salesorderid = h.salesorderid`，使用头表过滤订单时间、状态。
明细 → 产品：`d.productid = p.productid`。
产品 → 子分类：`p.productsubcategoryid = sc.productsubcategoryid`。
子分类 → 大分类：`sc.productcategoryid = c.productcategoryid`。
分类允许缺失，使用 LEFT JOIN 并保留“未分类”。
销售明细到产品的实际外键通过 `sales.specialofferproduct(specialofferid, productid)` 关联，不能把复合键拆成错误的一对多优惠关联。

## 避免重复计算
不能在产品明细粒度上 `SUM(h.subtotal)`。订单头税费和运费没有在资料中约定产品分摊方法，不直接分摊为各产品收入。
历史销售统计不要按当前在售标志删除已经下架产品，否则会丢失真实历史订单。

## SQL 示例与验证状态

### 2024 年已发货商品按大分类汇总销量、折后销售额和加权成交单价

- SQL ID：`sql_05_category_sales`
- 结果粒度：一行一个产品大分类，含未分类组
- 技术验证：只读执行通过，返回 4 行；业务语义未由负责人批准
- 口径说明：按明细公式计算折后金额，不使用头表 subtotal 分摊。

```sql
SELECT c.productcategoryid,
       COALESCE(c.name, '未分类') AS category_name,
       SUM(d.orderqty) AS units_sold,
       SUM(d.unitprice * (1 - d.unitpricediscount) * d.orderqty) AS product_sales_amount,
       SUM(d.unitprice * (1 - d.unitpricediscount) * d.orderqty)
           / NULLIF(SUM(d.orderqty), 0) AS weighted_unit_price
FROM sales.salesorderdetail d
JOIN sales.salesorderheader h ON h.salesorderid = d.salesorderid
JOIN production.product p ON p.productid = d.productid
LEFT JOIN production.productsubcategory sc ON sc.productsubcategoryid = p.productsubcategoryid
LEFT JOIN production.productcategory c ON c.productcategoryid = sc.productcategoryid
WHERE h.status = 5
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY c.productcategoryid, c.name
ORDER BY product_sales_amount DESC, c.productcategoryid NULLS LAST;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
