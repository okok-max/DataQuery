# 标准成本、价格差与利润口径边界

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_11_cost_and_profit`
- 类型：`business_rule`
- 业务域：`production`
- 常见问法：成本、毛利、利润、毛利率、标准成本、历史成本
- 审核状态：待业务负责人确认
- 涉及表：`production.product`, `production.productcosthistory`, `production.productlistpricehistory`, `production.transactionhistory`, `production.transactionhistoryarchive`

## 已知字段含义
production.product.standardcost 为产品主表标准成本，listprice 为主表标价。
productcosthistory 按产品与 startdate 保存成本历史，包含 enddate；productlistpricehistory 保存价格历史。
主表价格/成本与历史订单成交日期不一定同口径，不能用主表的当前标准成本直接声称历史实际销售成本。

## 可以明确计算的示例
当前主表标价与标准成本差：`listprice - standardcost`。
当前标准成本加价差比例：`(listprice - standardcost) / NULLIF(listprice, 0)`。
该比例的分母为主表标价；不能命名为已实现净利润率，也不能代替订单毛利。

## 毛利与净利润需要补充
历史毛利至少需要确认：订单净额口径、成本取实际还是标准、成本生效区间、税费运费处理、退货和币种。
历史成本关联必须防止同一产品/日期匹配多个成本区间，边界是否包含结束日需明确。
净利润还涉及期间费用等信息，本资料没有完整费用模型。
只给出“求利润”时，应先确认业务定义；不要自动使用 subtotal-totaldue 或销售额减采购额。

## SQL 示例与验证状态

### 查看可销售成品主表的标价、标准成本与价差

- SQL ID：`sql_11_price_cost_spread`
- 结果粒度：一行一个可销售标志为真的产品
- 技术验证：只读执行通过，返回 295 行；业务语义未由负责人批准
- 口径说明：只展示主表价差；输出字段和答案不得改称实际利润。

```sql
SELECT productid, name, listprice, standardcost,
       listprice - standardcost AS list_price_cost_spread,
       (listprice - standardcost) / NULLIF(listprice, 0) AS spread_ratio
FROM production.product
WHERE finishedgoodsflag IS TRUE
ORDER BY productid;
```

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
