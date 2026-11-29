# AdventureWorks 业务知识库资料（完整阅读版）

版本 0.1.0；整理日期 2026-10-16；适用当前 PostgreSQL 导入库。

包含 17 个主题和 17 条 SQL 示例。SQL 技术执行与汇总一致性已单独验证，经营口径仍需业务负责人确认。现已向量化并接入 Agent，详见 [RAG 使用说明](RAG_USAGE.md)。目录、机器可读资料及证据见 [README](README.md)。

## 阅读目录

1. [数据库范围、版本差异与数据覆盖](topics/01_environment.md)
2. [订单商品销售额、税费、运费与应收总额](topics/02_sales_amount.md)
3. [订单数、购买客户数与客单价](topics/03_order_count_aov.md)
4. [订单销售地区与地区销售额](topics/04_sales_territory.md)
5. [商品销量、折后销售额与分类销售](topics/05_product_sales.md)
6. [客户主数据、购买客户与门店关联](topics/06_customer.md)
7. [销售人员、年初至今字段与动态业绩](topics/07_salesperson_snapshot.md)
8. [销售配额历史、最近记录与比较周期](topics/08_quota_history.md)
9. [产品主数据、在售条件与当前价格](topics/09_product_master.md)
10. [库存快照、库位汇总与补货阈值](topics/10_inventory.md)
11. [标准成本、价格差与利润口径边界](topics/11_cost_and_profit.md)
12. [采购订单金额、完成状态与供应商](topics/12_purchasing.md)
13. [采购接收数量、拒收数量与加权拒收比例](topics/13_receipts_quality.md)
14. [当前在职员工、当前部门与人数统计](topics/14_current_employee_department.md)
15. [员工最近时薪、薪酬频次与部门平均值](topics/15_employee_hourly_pay.md)
16. [关联路径、重复计算与 NULL 处理](topics/16_join_rules.md)
17. [时间、币种、完整月份与缺失值约定](topics/17_time_currency_null.md)

---

## 数据库范围、版本差异与数据覆盖

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_01_environment`
- 类型：`environment`
- 业务域：`shared`
- 常见问法：AdventureWorks、数据库版本、没有linetotal、没有数据、数据年份
- 审核状态：环境事实，随导入数据变化复核
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`, `purchasing.purchaseorderheader`, `purchasing.purchaseorderdetail`, `production.workorder`

### 适用环境
本资料适用于当前 `adventureworks` PostgreSQL 导入库，使用小写 schema、表名和字段名。
业务 schema 为 `sales`、`person`、`production`、`purchasing`、`humanresources`，本次共核对 68 张业务表。
不能仅凭结构判断导入包的具体版本；不把当前 PostgreSQL 导入库称为官方原生 PostgreSQL 发行版。
Microsoft 原版脚本采用 SQL Server 语法，复制教程 SQL 前必须核对本地结构。

### 已核实的导入差异
- `sales.salesorderdetail` 没有 `linetotal`，请计算 `unitprice * (1 - unitpricediscount) * orderqty`。
- `purchasing.purchaseorderdetail` 没有 `linetotal`、`stockedqty`，分别计算 `unitprice * orderqty`、`receivedqty - rejectedqty`。
- `purchasing.purchaseorderheader` 没有 `totaldue`，需要时计算 `subtotal + taxamt + freight`。
- `production.workorder` 没有 `stockedqty`，原版派生数量可用 `orderqty - scrappedqty` 表示；不能自动解释为实际完工数量。
- 存在本地列注释引用原版已缺失计算列、或写错被引用字段名称的情况。实际列与外键约束优先于注释。
- 布尔型域字段使用 `TRUE/FALSE`，例如 `onlineorderflag IS TRUE`；不要直接套用 SQL Server 的 `= 1`。
- `sales.salesterritory` 的 `group` 是关键字形字段，引用时写 `t."group"`。

### 2026-10-16 核对到的数据覆盖
| 数据 | 最早日期 | 最晚日期 | 记录数 |
|---|---|---|---:|
| 销售订单 orderdate | 2022-05-30 | 2025-06-29 | 31,465 |
| 采购订单 orderdate | 2022-04-15 | 2025-09-21 | 4,012 |
| 销售配额 quotadate | 2022-05-30 | 2025-02-28 | 163 |

这些是本地样例快照观察值，不是动态承诺。2022 年销售数据从 5 月开始，2025 年销售数据截至 6 月。
2024 年销售记录覆盖 1 月 1 日到 12 月 31 日，因此示例通常固定查询 2024 年。
相对时间必须按实际查询日解释；查询当前年份为空时，不得偷偷改成 2024 年，也不能断言真实业务销售额为零。

### SQL 示例与验证状态

#### 核对销售订单数据的日期范围和行数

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 订单商品销售额、税费、运费与应收总额

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_02_sales_amount`
- 类型：`metric_definition`
- 业务域：`sales`
- 常见问法：销售额、销售收入、订单金额、含税金额、折扣后金额、revenue
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`

### 定义与计算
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

### 状态与日期
销售状态注释映射：1 处理中、2 已批准、3 缺货待供、4 已拒绝、5 已发货、6 已取消。
本地 CHECK 约束允许 0 到 8，注释只解释 1 到 6；未来遇到其余值应标为未解释状态，不能自行命名。
本地快照 31,465 张订单全部为状态 5，不能据此认为所有环境只有一种状态。
示例明确采用“已发货订单”，过滤 `status = 5`，按 `orderdate` 归属年度；该选择仍需业务确认。
如果用户要统计发货月份，应改用 `shipdate`，不能继续按下单月份解释。

### 核对证据
本地全部订单的 totaldue 恒等式在 0.01 容差内通过。
明细派生金额汇总与订单头 subtotal 对账：31,465 张订单均在 0.01 容差内，最大观察差异为 0.00005000。
该对账证明当前数据的计算关系，不证明退款、收入确认或付款规则。

### 需要业务确认
“销售额”默认取 subtotal 还是 totaldue；哪些状态计入；按订单日期还是发货日期；退款退货数据来源；币种与汇率规则。

### SQL 示例与验证状态

#### 2024 年已发货订单的商品金额、税费、运费和应收总额分别是多少？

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 订单数、购买客户数与客单价

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_03_order_count_aov`
- 类型：`metric_definition`
- 业务域：`sales`
- 常见问法：订单数、订单量、客户数、购买人数、客单价、平均订单金额、AOV
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`

### 统计粒度与公式
- 订单头 `sales.salesorderheader` 一行一个订单，主键为 `salesorderid`。
- 订单数：在已筛选的订单头上 `COUNT(*)`；如果已经关联明细，应先恢复订单粒度，或明确使用 `COUNT(DISTINCT salesorderid)`。
- 购买客户数：同一统计区间、同一订单状态范围内的 `COUNT(DISTINCT customerid)`。
- 商品金额口径的平均订单金额（AOV）：`SUM(subtotal) / NULLIF(COUNT(*), 0)`，在订单头上也可用 `AVG(subtotal)`。
- 每购买客户消费额：`SUM(subtotal) / NULLIF(COUNT(DISTINCT customerid), 0)`，与平均每单金额不同。
- 明细条数、购买商品数量与订单数分别是 `COUNT(*)`、`SUM(orderqty)`、去重订单数，不要混用。

### 汇总与空值规则
不能直接平均不同月份的客单价，应使用总金额除以总订单数重新计算。
零订单期间的平均订单金额未定义，保留 NULL；是否在界面显示 0 需要单独约定。
示例只返回存在已发货订单的月份；完整月份补零规则见“时间、币种与空值”条目。
“客单价”在不同业务里可能指每单或每客户；提问只写客单价时，应说明采用哪一种定义。

### SQL 示例与验证状态

#### 2024 年每月已发货订单数、购买客户数和平均每单商品金额是多少？

- SQL ID：`sql_03_monthly_aov`
- 结果粒度：一行一个有订单的月份
- 技术验证：只读执行通过，返回 12 行；业务语义未由负责人批准
- 口径说明：平均订单金额使用订单头口径，不将购买客户数作为分母。

```sql
SELECT DATE_TRUNC('month', orderdate)::date AS month,
       COUNT(*) AS order_count,
       COUNT(DISTINCT customerid) AS purchasing_customer_count,
       SUM(subtotal) AS product_sales_amount,
       SUM(subtotal) / NULLIF(COUNT(*), 0) AS average_order_amount
FROM sales.salesorderheader
WHERE status = 5
  AND orderdate >= DATE '2024-01-01'
  AND orderdate < DATE '2025-01-01'
GROUP BY DATE_TRUNC('month', orderdate)::date
ORDER BY month;
```

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 订单销售地区与地区销售额

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_04_sales_territory`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：地区销售额、区域业绩、销售区域、国家地区、territory
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesterritory`, `sales.customer`, `sales.salesperson`

### 三种地区字段
- `salesorderheader.territoryid`：订单记录的销售地区，地区销售汇总优先明确使用该字段。
- `customer.territoryid`：客户记录的地区。
- `salesperson.territoryid`：销售人员当前分配地区。
这三个地区不能随意替换；按客户地区、人员当前地区、订单地区统计会回答不同问题。

### 关联与粒度
`sales.salesorderheader.territoryid = sales.salesterritory.territoryid` 是多对一关联。
输出按 `territoryid` 和地区名称一起分组，避免仅凭相同名称合并不同对象。
使用 LEFT JOIN 可保留地区缺失的订单；示例将这类结果明确标成“未分配地区”。
`countryregioncode` 是国家或地区编码；`"group"` 是地区分组字段，引用时必须加双引号。

### 需要业务确认
地区归属依据；未分配地区是否保留；历史订单是否应使用历史归属。
示例按订单记录的地区汇总，不用人员当前地区回写历史订单。

### SQL 示例与验证状态

#### 2024 年各订单销售地区的已发货商品销售额和订单数是多少？

- SQL ID：`sql_04_territory_sales`
- 结果粒度：一行一个订单地区，含未分配组
- 技术验证：只读执行通过，返回 10 行；业务语义未由负责人批准
- 口径说明：不连接销售明细，因此订单数与头表金额不被放大。

```sql
SELECT h.territoryid,
       COALESCE(t.name, '未分配地区') AS territory_name,
       COUNT(*) AS order_count,
       SUM(h.subtotal) AS product_sales_amount
FROM sales.salesorderheader h
LEFT JOIN sales.salesterritory t ON t.territoryid = h.territoryid
WHERE h.status = 5
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY h.territoryid, t.name
ORDER BY product_sales_amount DESC, h.territoryid NULLS LAST;
```

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 商品销量、折后销售额与分类销售

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_05_product_sales`
- 类型：`metric_definition`
- 业务域：`sales`
- 常见问法：商品销量、产品销售额、销售数量、商品分类、折扣、产品排行
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`, `production.product`, `production.productsubcategory`, `production.productcategory`

### 数据来源与公式
销售明细主键为 `(salesorderid, salesorderdetailid)`，同一产品可以出现在许多明细行中。
- 销量：`SUM(d.orderqty)`；单位是件/源数据数量单位，不是明细条数。
- 商品折后销售额：`SUM(d.unitprice * (1 - d.unitpricediscount) * d.orderqty)`。
- 商品平均成交单价：折后销售额 / `NULLIF(SUM(orderqty), 0)`，是数量加权平均值。
- 该商品涉及订单数：`COUNT(DISTINCT d.salesorderid)`。
本地没有 `d.linetotal`。产品主表 `listprice` 不是历史订单成交单价。

### 关联路径
明细 → 订单头：`d.salesorderid = h.salesorderid`，使用头表过滤订单时间、状态。
明细 → 产品：`d.productid = p.productid`。
产品 → 子分类：`p.productsubcategoryid = sc.productsubcategoryid`。
子分类 → 大分类：`sc.productcategoryid = c.productcategoryid`。
分类允许缺失，使用 LEFT JOIN 并保留“未分类”。
销售明细到产品的实际外键通过 `sales.specialofferproduct(specialofferid, productid)` 关联，不能把复合键拆成错误的一对多优惠关联。

### 避免重复计算
不能在产品明细粒度上 `SUM(h.subtotal)`。订单头税费和运费没有在资料中约定产品分摊方法，不直接分摊为各产品收入。
历史销售统计不要按当前在售标志删除已经下架产品，否则会丢失真实历史订单。

### SQL 示例与验证状态

#### 2024 年已发货商品按大分类汇总销量、折后销售额和加权成交单价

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 客户主数据、购买客户与门店关联

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_06_customer`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：客户、个人客户、门店客户、客户消费、未下单客户、客户名称
- 审核状态：待业务负责人确认
- 涉及表：`sales.customer`, `sales.store`, `person.person`, `sales.salesorderheader`

### 实体与关联
客户标识为 `sales.customer.customerid`，订单通过 `salesorderheader.customerid` 关联它。
`customer.personid` 关联 `person.person.businessentityid`，`customer.storeid` 关联 `sales.store.businessentityid`。
不能把 customerid 当成 businessentityid，直接关联 person.person。

### 本地观察与分类限制
客户表 19,820 行：仅 personid 有值 18,484 行；仅 storeid 有值 701 行；两者都有值 635 行。
因此“有 personid”和“有 storeid”是可重叠集合，两个数量不能直接相加作为不重复客户总数。
如果需要互斥类型，可提议“storeid 非空优先归入门店关联客户”，但必须明确这是新约定，等待业务确认。
展示名称可提议门店名优先、否则拼接个人姓名；展示规则不改变客户唯一标识。

### 客户数量口径
主数据客户数统计 customer 表；期间购买客户数统计期间订单里的去重 customerid。
如果要列出未购买客户，用 NOT EXISTS，或对预聚合订单结果 LEFT JOIN 后判断无匹配。
客户和姓名关联使用 LEFT JOIN，避免只有门店记录的客户被 INNER JOIN 个人表误删。
本资料不定义活跃客户、流失客户、会员或客户生命周期价值；这些术语需要另行确认周期和算法。

### SQL 示例与验证状态

#### 2024 年已发货商品销售额最高的 20 个客户，保留客户主数据并显示名称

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 销售人员、年初至今字段与动态业绩

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_07_salesperson_snapshot`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：销售人员、销售员、年初至今、YTD、去年业绩、销售排行、佣金
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesperson`, `person.person`, `sales.salesterritory`, `sales.salesorderheader`

### 人员与字段
销售人员主键为 `salesperson.businessentityid`，它对应 employee/person 的 businessentityid。
`salesytd`、`saleslastyear` 是主表中存储的年度汇总字段；`salesquota` 是人员主表配额字段。
它们不随系统日期自动计算。样例库人员 modifieddate 和地区 modifieddate 分属不同历史区间，不能用这些修改时间推导统一的业绩基准年。
用户明确要求源表 SalesYTD 时可直接读取；用户要求某自然年度实际订单业绩时，应按订单日期汇总 subtotal。
`salesytd / saleslastyear` 不是“2025 年同比”的通用公式，除非已确认这两个字段对应的年份和口径。

### 空地区与人员范围
本地销售人员 17 人，其中 3 人未分配地区。展示全部销售人员时，地区关联用 LEFT JOIN。
全体人员统一排名不需要 PARTITION BY；只有“每个地区内部排名”才按地区分区。
RANK 并列保留相同名次；ROW_NUMBER 会区分每行；NTILE 分配行数近似均匀分组，其并列拆分需稳定排序。

### 不应自动推导的指标
`bonus`、`commissionpct` 不能在未确认结算规则时直接生成应付奖金或佣金金额。
没有 salespersonid 的订单不能凭客户当前负责人自动认领；需要明确历史业绩归属规则。

### SQL 示例与验证状态

#### 按销售人员主表存储的 SalesYTD 对所有销售人员排名，并保留未分配地区者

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 销售配额历史、最近记录与比较周期

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_08_quota_history`
- 类型：`business_rule`
- 业务域：`sales`
- 常见问法：销售目标、配额、quota、上一期、下一期、配额完成率
- 审核状态：待业务负责人确认
- 涉及表：`sales.salespersonquotahistory`, `sales.salesperson`, `sales.salesorderheader`

### 记录含义与粒度
`sales.salespersonquotahistory` 主键为 `(businessentityid, quotadate)`，一行表示某人员在某配额日期的记录。
不能仅凭日期列假定每个自然季度都有一条，也不能将配额历史的全部记录默认相加解释为年度目标。
主表 salesperson.salesquota 与历史 salesquota 的更新规则，需要业务确认后再选用。

### 时间比较
“上一条记录”用 `LAG`，按人员 PARTITION BY、按 quotadate 排序。
“上一季度”“上一年同季度”要求匹配日历周期，遇到缺期不能直接用 LAG 的上一条冒充。
对历史记录先过滤年份再使用 LAG，会失去过滤区间之前的上一条；是否允许跨年度比较要先明确。
首条记录无上一期时，默认 NULL；显示 0 属于展示约定。

### 完成率待确认
目标期限、实际销售金额口径、人员归属、是否含税及汇率必须对齐后，才能计算“实际/目标”。
下面的 SQL 只回答截点之前最近一条配额记录，不把它命名为已确认的年度目标。

### SQL 示例与验证状态

#### 查询每位销售人员在 2025-01-01 之前最近一次记录的配额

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 产品主数据、在售条件与当前价格

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_09_product_master`
- 类型：`business_rule`
- 业务域：`production`
- 常见问法：产品、在售商品、停售、商品价格、产品线、产品分类
- 审核状态：待业务负责人确认
- 涉及表：`production.product`, `production.productsubcategory`, `production.productcategory`

### 标识与属性
产品唯一标识为 productid；productnumber 为产品编号，name 为显示名称。
finishedgoodsflag 为可销售成品标志；makeflag 区分外购与内部制造，不能拿 makeflag 判断是否在售。
listprice 是产品主表标价，standardcost 是主表标准成本；历史订单实际单价读取 salesorderdetail.unitprice。
产品线：R 公路、M 山地、T 旅行、S 标准；class 为 H/M/L，style 为 W/M/U，字母 M 在不同字段含义不同。

### 在售判定草案
若要按日期判断在售，可提议同时满足：finishedgoodsflag IS TRUE、sellstartdate 不为空且不晚于截点，sellenddate 和 discontinueddate 均未到达。
以下示例把 sellenddate/discontinueddate 当作停止销售的起点，即截点当天不再在售；这属于边界约定，需要业务确认。
仅有 sellstartdate 不为空，不足以证明查询日仍然在售。
在售不等于有库存，有库存也不等于可对客户销售。
历史销售额统计应保留历史成交产品，不按当前在售条件回删历史订单。

### SQL 示例与验证状态

#### 按示例边界约定，列出 2025-06-29 可销售的产品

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 库存快照、库位汇总与补货阈值

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_10_inventory`
- 类型：`metric_definition`
- 业务域：`production`
- 常见问法：库存、缺货、安全库存、补货点、仓库、库存预警
- 审核状态：待业务负责人确认
- 涉及表：`production.productinventory`, `production.product`, `production.location`

### 统计粒度与公式
productinventory 主键是 `(productid, locationid)`，一行一个产品在一个库存位置的记录。
产品总记录库存 = 按 productid 汇总 `SUM(quantity)`，不能仅取某一库位的 quantity。
本地 1,069 条库存记录覆盖 432 个不同产品；这些是样例快照数量，不是持续更新的监控指标。
没有库存记录表示“未记录库存”，与已有记录且 quantity=0 不同；本资料不自动将缺失记录解释为缺货。

### 阈值解释
product.safetystocklevel 为安全库存水平；reorderpoint 为补货触发阈值；两个字段用途不同。
本示例提议“已记录库存小于等于 reorderpoint”作为预警条件，但不自动生成采购或生产任务。
库位是否纳入可用库存、预留/在途/损坏库存如何扣除，当前表不足以自动确认。
本表提供当前样例快照，不能仅靠 modifieddate 还原任意历史日期的库存，也不直接证明可承诺库存。

### SQL 示例与验证状态

#### 列出有库存记录且总数量不高于补货点的产品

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 标准成本、价格差与利润口径边界

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_11_cost_and_profit`
- 类型：`business_rule`
- 业务域：`production`
- 常见问法：成本、毛利、利润、毛利率、标准成本、历史成本
- 审核状态：待业务负责人确认
- 涉及表：`production.product`, `production.productcosthistory`, `production.productlistpricehistory`, `production.transactionhistory`, `production.transactionhistoryarchive`

### 已知字段含义
production.product.standardcost 为产品主表标准成本，listprice 为主表标价。
productcosthistory 按产品与 startdate 保存成本历史，包含 enddate；productlistpricehistory 保存价格历史。
主表价格/成本与历史订单成交日期不一定同口径，不能用主表的当前标准成本直接声称历史实际销售成本。

### 可以明确计算的示例
当前主表标价与标准成本差：`listprice - standardcost`。
当前标准成本加价差比例：`(listprice - standardcost) / NULLIF(listprice, 0)`。
该比例的分母为主表标价；不能命名为已实现净利润率，也不能代替订单毛利。

### 毛利与净利润需要补充
历史毛利至少需要确认：订单净额口径、成本取实际还是标准、成本生效区间、税费运费处理、退货和币种。
历史成本关联必须防止同一产品/日期匹配多个成本区间，边界是否包含结束日需明确。
净利润还涉及期间费用等信息，本资料没有完整费用模型。
只给出“求利润”时，应先确认业务定义；不要自动使用 subtotal-totaldue 或销售额减采购额。

### SQL 示例与验证状态

#### 查看可销售成品主表的标价、标准成本与价差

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 采购订单金额、完成状态与供应商

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_12_purchasing`
- 类型：`metric_definition`
- 业务域：`purchasing`
- 常见问法：采购额、采购金额、供应商、采购订单、采购应付、供应商排行
- 审核状态：待业务负责人确认
- 涉及表：`purchasing.purchaseorderheader`, `purchasing.purchaseorderdetail`, `purchasing.vendor`

### 实体与金额
采购订单头主键 purchaseorderid；明细主键 `(purchaseorderid, purchaseorderdetailid)`。
头表 vendorid 关联 vendor.businessentityid；不要将 vendorid 当成 productid 或 customerid。
- 采购商品订单金额：头表 `SUM(subtotal)`。
- 含税运采购订单总额：`SUM(subtotal + taxamt + freight)`，本地没有头表 totaldue。
- 采购明细商品金额：`unitprice * orderqty`，本地没有明细 linetotal。
本地 4,012 张采购订单的明细金额与头表 subtotal 在 0.01 容差内均一致。
这些金额是订单口径，不证明已经支付，也不直接代表已接收或已入库商品价值。

### 状态与日期
采购状态：1 待处理、2 已批准、3 已拒绝、4 已完成。不要与销售订单的状态码互换。
示例明确统计状态 4 的已完成采购订单，以头表 orderdate 归属年度。
purchaseorderheader.shipdate 注释含义为供应商预计发运日期，不能当作真实收货日期或付款日期。

### 供应商字段
vendor.activeflag 为当前是否使用的标志；历史采购统计不应默认剔除当前已停用供应商。
preferredvendorstatus 表示供应商偏好；creditrating 取 1 到 5，较小值对应较优评级，不能反向排序解读。

### SQL 示例与验证状态

#### 按供应商汇总 2024 年下单且状态为已完成的采购订单金额

- SQL ID：`sql_12_supplier_purchases`
- 结果粒度：一行一个供应商
- 技术验证：只读执行通过，返回 79 行；业务语义未由负责人批准
- 口径说明：以采购下单日期归属年度，不标注为年度已付款或年度实际入库金额。

```sql
SELECT h.vendorid, v.name AS vendor_name,
       COUNT(*) AS completed_order_count,
       SUM(h.subtotal) AS purchase_product_amount,
       SUM(h.subtotal + h.taxamt + h.freight) AS purchase_order_total
FROM purchasing.purchaseorderheader h
JOIN purchasing.vendor v ON v.businessentityid = h.vendorid
WHERE h.status = 4
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY h.vendorid, v.name
ORDER BY purchase_product_amount DESC, h.vendorid;
```

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 采购接收数量、拒收数量与加权拒收比例

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_13_receipts_quality`
- 类型：`metric_definition`
- 业务域：`purchasing`
- 常见问法：收货、入库、拒收率、质检、合格数量、收到货物
- 审核状态：待业务负责人确认
- 涉及表：`purchasing.purchaseorderdetail`, `purchasing.purchaseorderheader`, `purchasing.vendor`

### 数量与比例
采购明细 receivedqty 为记录的接收数量，rejectedqty 为检验拒收数量。
派生接收减拒收数量：`receivedqty - rejectedqty`，本地没有 stockedqty 列；不额外推断仓库库存已经变化。
加权拒收比例：`SUM(rejectedqty) / NULLIF(SUM(receivedqty), 0)`。
拒收比例不是逐行拒收比例的简单平均；展示百分数时乘以 100，必须注明单位。
接收数量合计为 0 时比例保留 NULL，表示不可计算。

### 时间与范围限制
当前资料没有确认逐次收货的真实事件时间。
以下 SQL 统计的是“2024 年下单且当前状态已完成的采购订单明细中，累计记录的接收/拒收数量”。
不能把结果简称为“2024 年实际收货数量”或“2024 年实际入库数量”。
本地观察未发现 rejectedqty > receivedqty，不代表未来数据不会出现需核对记录。

### SQL 示例与验证状态

#### 按供应商汇总 2024 年下单的已完成采购订单明细累计接收量和加权拒收百分比

- SQL ID：`sql_13_receipt_quality`
- 结果粒度：一行一个供应商
- 技术验证：只读执行通过，返回 79 行；业务语义未由负责人批准
- 口径说明：这里按采购下单年筛选；不声称有实际收货事件时间。

```sql
SELECT h.vendorid, v.name AS vendor_name,
       SUM(d.receivedqty) AS recorded_received_quantity,
       SUM(d.rejectedqty) AS recorded_rejected_quantity,
       SUM(d.receivedqty - d.rejectedqty) AS received_minus_rejected_quantity,
       100.0 * SUM(d.rejectedqty) / NULLIF(SUM(d.receivedqty), 0) AS rejection_percent
FROM purchasing.purchaseorderheader h
JOIN purchasing.purchaseorderdetail d ON d.purchaseorderid = h.purchaseorderid
JOIN purchasing.vendor v ON v.businessentityid = h.vendorid
WHERE h.status = 4
  AND h.orderdate >= DATE '2024-01-01'
  AND h.orderdate < DATE '2025-01-01'
GROUP BY h.vendorid, v.name
ORDER BY h.vendorid;
```

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 当前在职员工、当前部门与人数统计

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_14_current_employee_department`
- 类型：`metric_definition`
- 业务域：`humanresources`
- 常见问法：员工数、在职人数、当前部门、部门人数、员工调动、人员编制
- 审核状态：待业务负责人确认
- 涉及表：`humanresources.employee`, `humanresources.employeedepartmenthistory`, `humanresources.department`, `person.person`

### 身份与当前状态
员工唯一标识 employee.businessentityid，与 person.person.businessentityid 关联姓名。
employee.currentflag IS TRUE 表示主表当前在职/活跃标志，不使用任职历史 enddate 是否为空替代它。
employeedepartmenthistory.enddate IS NULL 表示当前部门任职记录，历史部门记录不计入当前部门人数。
本地员工 290 人、当前部门任职记录 290 条且覆盖 290 个不同员工；这里只是当前数据观察。

### 计数规则
当前在职人数：employee 上按 currentflag 过滤后计数。
当前部门在职人数：当前部门任职 + 在职标志，以员工去重计数。
部门历史表包含班次 shiftid；未来一个员工可能有多条当前记录，不能默认任职记录数等于人数。
若员工归属多个部门，各部门人数之和不一定等于公司去重人数。
部门表 LEFT JOIN 人数聚合可保留没有当前员工的部门，显示 0。

### 历史查询边界
“某一天在职人数”需要确认离职事件或状态历史；不能用当前 currentflag 回推。
部门历史 startdate/enddate 可用于任职时段分析，但结束日是否计入需统一约定。
岗位 jobtitle 与部门名称属于不同维度；“最新入职”按 hiredate，“最近调动”按任职 startdate。

### SQL 示例与验证状态

#### 每个部门当前在职员工数，包括零人部门

- SQL ID：`sql_14_department_headcount`
- 结果粒度：一行一个部门
- 技术验证：只读执行通过，返回 16 行；业务语义未由负责人批准
- 口径说明：人数使用员工去重，部门展示包括零人部门。

```sql
WITH headcount AS (
    SELECT dh.departmentid, COUNT(DISTINCT e.businessentityid) AS employee_count
    FROM humanresources.employeedepartmenthistory dh
    JOIN humanresources.employee e ON e.businessentityid = dh.businessentityid
    WHERE dh.enddate IS NULL AND e.currentflag IS TRUE
    GROUP BY dh.departmentid
)
SELECT d.departmentid, d.name AS department_name,
       COALESCE(h.employee_count, 0) AS current_employee_count
FROM humanresources.department d
LEFT JOIN headcount h ON h.departmentid = d.departmentid
ORDER BY d.departmentid;
```

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 员工最近时薪、薪酬频次与部门平均值

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_15_employee_hourly_pay`
- 类型：`metric_definition`
- 业务域：`humanresources`
- 常见问法：薪资、工资、时薪、平均薪资、最近工资、月薪、年薪
- 审核状态：待业务负责人确认
- 涉及表：`humanresources.employeepayhistory`, `humanresources.employee`, `humanresources.employeedepartmenthistory`, `humanresources.department`

### 字段含义
employeepayhistory.rate 是小时薪酬标准（时薪），不能直接命名为月薪或年薪。
ratechangedate 是该薪酬变更生效时间；主键 `(businessentityid, ratechangedate)`。
payfrequency 取 1 表示按月发放、2 表示每两周发放，但它不会把 rate 的计价单位变成月薪或双周薪。
employee.salariedflag 是岗位薪酬类别标志，不足以计算实际全年支付工资。

### 最近记录与平均值
以人员为单位，按 ratechangedate 降序取最近一条，再计算部门平均时薪。
不能先平均所有历史 rate，也不能将 ratechangedate 最小值当作当前工资。
未来生效薪酬是否生效需由查询截点决定；下面按执行当天之前（含当天）的最近记录计算。
若要求固定历史日，薪酬截点和部门归属截点都应一同调整，不能继续用当前部门。
没有薪酬记录的人员应标注缺失；不要默认补 0 拉低平均值。
部门平均值为已匹配薪酬人员的简单算术平均，不是按工时加权的工资成本。

### 需要业务确认
工资计价币种、时薪转月薪/年薪的工时假设、加班奖金扣款、部门归属及历史截点。

### SQL 示例与验证状态

#### 当前部门在职员工的最近时薪平均值，以及参与平均的人数

- SQL ID：`sql_15_department_hourly_pay`
- 结果粒度：一行一个有匹配薪酬的当前部门
- 技术验证：只读执行通过，返回 16 行；业务语义未由负责人批准
- 口径说明：薪酬只输出部门聚合，不导出个人工资值；人数表示有薪酬记录的参与人员。

```sql
WITH latest_pay AS (
    SELECT DISTINCT ON (businessentityid) businessentityid, rate
    FROM humanresources.employeepayhistory
    WHERE ratechangedate < CURRENT_DATE + INTERVAL '1 day'
    ORDER BY businessentityid, ratechangedate DESC
), current_department AS (
    SELECT DISTINCT businessentityid, departmentid
    FROM humanresources.employeedepartmenthistory
    WHERE enddate IS NULL
)
SELECT d.departmentid, d.name AS department_name,
       COUNT(*) AS employees_with_pay,
       AVG(p.rate) AS average_latest_hourly_rate
FROM current_department dh
JOIN humanresources.employee e ON e.businessentityid = dh.businessentityid
JOIN latest_pay p ON p.businessentityid = e.businessentityid
JOIN humanresources.department d ON d.departmentid = dh.departmentid
WHERE e.currentflag IS TRUE
GROUP BY d.departmentid, d.name
ORDER BY d.departmentid;
```

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 关联路径、重复计算与 NULL 处理

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_16_join_rules`
- 类型：`business_rule`
- 业务域：`shared`
- 常见问法：关联、JOIN、重复金额、重复行、没有订单、空值、地址
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.salesorderdetail`, `sales.customer`, `person.person`, `person.businessentityaddress`, `person.address`, `humanresources.employeepayhistory`

### 常用路径与关系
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

### 一对多关联的金额与人数
订单头关联明细后，订单头金额会按明细条数复制；先按业务目标选定粒度。
`SUM(DISTINCT subtotal)` 不是修复重复订单金额的方法，因为不同订单可能恰好金额相同。
需要订单金额时应在订单粒度聚合；需要产品金额时应使用明细计算公式。
“买过某产品的客户”可用 EXISTS，避免仅为筛选而放大客户行数。

### 地址与 NULL
不要使用不存在的 `person.person.addressid`。人员/实体地址走 businessentityaddress。
地址关联可能产生多行，需确认地址类型和日期；取最小 addressid 只能作为技术选行规则，不能称为默认住宅或首选地址。
LEFT JOIN 后 WHERE 右表非空条件会删除没有匹配记录的左表行；条件位置要与问题范围一致。
计数保留无匹配组时用 COUNT(右表主键)，不要让 COUNT(*) 把占位行计为真实订单。
NOT EXISTS 可用于明确的“没有匹配订单”问题；不要为保留全部记录的 FULL/LEFT JOIN 自动增加反向排除条件。

### SQL 示例与验证状态

#### 统计 2024 年没有已发货订单的客户主数据数量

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

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

---

## 时间、币种、完整月份与缺失值约定

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_17_time_currency_null`
- 类型：`business_rule`
- 业务域：`shared`
- 常见问法：去年、最近一年、同比、环比、完整月份、币种、汇率、缺失值、补零
- 审核状态：待业务负责人确认
- 涉及表：`sales.salesorderheader`, `sales.currencyrate`, `sales.salesperson`, `sales.salesterritory`

### 时间约定草案
自然年使用 `[当年1月1日, 次年1月1日)`；月份使用 `[当月1日, 下月1日)`，避免漏掉结束日带时间的订单。
“去年”按实际查询日期的上一个自然年；“最近12个月”与“最近365天”并不完全相同，应说明起止点。
orderdate、shipdate、duedate、modifieddate 分别表示不同事件或属性，不混用。
本地订单时间为 timestamp without time zone，业务时区没有从字段类型中得到确认；不能自动套用 UTC 或北京时间换算。
数据覆盖截至 2025 年不意味着查询日仍在 2025 年；无法覆盖所问期间时应说明范围。

### 同比与环比
同比需要相同日历期间，环比需要相邻期间。2025 年样例只到 6 月，不能把它与完整 2024 年直接作全年同比。
若使用截至某日的年内累计，应将去年期间截到可比较的同一日期范围，并明确闰年、时区和截止时刻规则。
LAG 的上一行只表示上一条记录；缺失月份时先生成日历，再比较相邻月份。

### 缺失与补零
订单数、销量、金额在“确认无匹配记录”的完整月份报表中可约定补零；样例缺失整个时间段时不应断言真实业务为零。
平均值、比率在分母为零时用 NULL，使用 NULLIF 防止除零。
地区缺失用单独组保留；不要把 NULL 地区自动分配给某人员地区。
下例固定 2024 年生成 12 个月，补零只是报表展示约定。

### 币种约定待确认
currencyrate 记录 fromcurrencycode、tocurrencycode、averagerate、endofdayrate；有这些字段并不自动说明某个金额字段的记账币种。
本资料不声称订单金额都是人民币或美元，不按单个比率擅自乘除换算。
外币报表需确认源币种、目标币种、汇率方向、日期、取平均还是期末汇率和无汇率时的处理。

### SQL 示例与验证状态

#### 2024 年每月已发货订单数和商品销售额，显示完整 12 个月

- SQL ID：`sql_17_complete_months`
- 结果粒度：一行一个自然月，始终为 12 行
- 技术验证：只读执行通过，返回 12 行；业务语义未由负责人批准
- 口径说明：月份表独立生成，时间范围固定；补零不代表当前年份具有完整数据。

```sql
WITH months AS (
    SELECT GENERATE_SERIES(TIMESTAMP '2024-01-01', TIMESTAMP '2024-12-01', INTERVAL '1 month')::date AS month
), monthly AS (
    SELECT DATE_TRUNC('month', orderdate)::date AS month,
           COUNT(*) AS order_count, SUM(subtotal) AS product_sales_amount
    FROM sales.salesorderheader
    WHERE status = 5
      AND orderdate >= DATE '2024-01-01'
      AND orderdate < DATE '2025-01-01'
    GROUP BY DATE_TRUNC('month', orderdate)::date
)
SELECT m.month, COALESCE(s.order_count, 0) AS order_count,
       COALESCE(s.product_sales_amount, 0) AS product_sales_amount
FROM months m
LEFT JOIN monthly s ON s.month = m.month
ORDER BY m.month;
```

### 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。

