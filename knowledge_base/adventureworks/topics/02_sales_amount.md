# 订单商品销售额、税费、运费与应收总额

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_02_sales_amount`
- 类型：`metric_definition`
- 业务域：`sales`
- 常见问法：销售额、销售收入、订单金额、含税金额、折扣后金额、revenue
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`

## 定义与计算
本资料将“订单商品销售额”明确命名为订单商品折扣后金额，不含税费和运费。
原始字段金额单位沿用数据集单位；没有得到币种确认前，不标记为人民币或美元，也不进行跨币种汇总推断。

| 指标 | 公式 | 统计来源 |
|---|---|---|
| 商品销售额 | `SUM(subtotal)` | 一行一订单的订单头 |
| 税额 | `SUM(taxamt)` | 订单头 |
| 运费 | `SUM(freight)` | 订单头 |
| 订单应收总额 | `SUM(totaldue)` | 订单头 |
| 商品明细折后金额 | `unitprice * (1 - unitpricediscount) * orderqty` | 销售明细 |

`totaldue = subtotal + taxamt + freight`。`unitpricediscount` 在明细公式中按比例使用；本地观察值为 0 到 0.4。
不要对已折后的 subtotal 再扣一次折扣；不要把应收总额直接描述成已经收款，也不要称为利润或审计确认的营业收入。

## 状态与日期
销售状态注释映射：1 处理中、2 已批准、3 缺货待供、4 已拒绝、5 已发货、6 已取消。
本地 CHECK 约束允许 0 到 8，注释只解释 1 到 6；未来遇到其余值应标为未解释状态，不能自行命名。
本地快照 31,465 张订单全部为状态 5，不能据此认为所有环境只有一种状态。
示例明确采用“已发货订单”，过滤 `status = 5`，按 `orderdate` 归属年度；该选择仍需业务确认。
如果用户要统计发货月份，应改用 `shipdate`，不能继续按下单月份解释。

## 核对证据
本地全部订单的 totaldue 恒等式在 0.01 容差内通过。
明细派生金额汇总与订单头 subtotal 对账：31,465 张订单均在 0.01 容差内，最大观察差异为 0.00005000。
该对账证明当前数据的计算关系，不证明退款、收入确认或付款规则。

## 需要业务确认
“销售额”默认取 subtotal 还是 totaldue；哪些状态计入；按订单日期还是发货日期；退款退货数据来源；币种与汇率规则。

## SQL 示例与验证状态

### 2024 年已发货订单的商品金额、税费、运费和应收总额分别是多少？

- SQL ID：`sql_02_sales_amount`
- 结果粒度：2024 年汇总一行
- 技术验证：只读执行通过，返回 1 行；业务语义未由负责人批准
- 口径说明：商品金额和应收总额分别输出，不将两者混称为同一指标。

```sql
SELECT COUNT(*) AS shipped_order_count,
       SUM(subtotal) AS product_sales_amount,
       SUM(taxamt) AS tax_amount,
       SUM(freight) AS freight_amount,
       SUM(totaldue) AS order_total_due
FROM sales.salesorderheader
WHERE status = 5
  AND orderdate >= DATE '2024-01-01'
  AND orderdate < DATE '2025-01-01';
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
