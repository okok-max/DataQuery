# AdventureWorks 业务知识库资料（PostgreSQL 本地版）

版本：0.1.0 · 整理日期：2026-10-16 · 状态：可供阅读和 RAG 接入准备的业务口径草案。

这份资料根据当前 `adventureworks` 库实际结构、列注释、约束与只读 SQL 核对整理。
不是已经生效的企业经营制度，也没有由业务负责人批准。技术验证与业务审核分开记录。
业务资料现已切分为 66 个片段，通过 BGE-M3（1024 维）写入独立 pgvector 表，并接入普通 Agent 上下文增强。接入没有修改 AdventureWorks 业务数据；使用方法见 [RAG 使用说明](RAG_USAGE.md)。

## 从哪里开始

1. 先读 [数据库范围与导入差异](topics/01_environment.md)。
2. 销售分析先读 [商品销售额](topics/02_sales_amount.md)、[订单数与客单价](topics/03_order_count_aov.md)、[关联规则](topics/16_join_rules.md)。
3. 审核“需要业务确认”内容，确认后再提升相应条目的业务审核状态。
4. 后续 RAG 可读取 `rag_documents.jsonl`；不要递归把 evidence 下原始结构全部当成业务知识导入。

## 主题目录

| 主题 | 业务域 | SQL 示例数 |
|---|---|---:|
| [数据库范围、版本差异与数据覆盖](topics/01_environment.md) | shared | 1 |
| [订单商品销售额、税费、运费与应收总额](topics/02_sales_amount.md) | sales | 1 |
| [订单数、购买客户数与客单价](topics/03_order_count_aov.md) | sales | 1 |
| [订单销售地区与地区销售额](topics/04_sales_territory.md) | sales | 1 |
| [商品销量、折后销售额与分类销售](topics/05_product_sales.md) | sales | 1 |
| [客户主数据、购买客户与门店关联](topics/06_customer.md) | sales | 1 |
| [销售人员、年初至今字段与动态业绩](topics/07_salesperson_snapshot.md) | sales | 1 |
| [销售配额历史、最近记录与比较周期](topics/08_quota_history.md) | sales | 1 |
| [产品主数据、在售条件与当前价格](topics/09_product_master.md) | production | 1 |
| [库存快照、库位汇总与补货阈值](topics/10_inventory.md) | production | 1 |
| [标准成本、价格差与利润口径边界](topics/11_cost_and_profit.md) | production | 1 |
| [采购订单金额、完成状态与供应商](topics/12_purchasing.md) | purchasing | 1 |
| [采购接收数量、拒收数量与加权拒收比例](topics/13_receipts_quality.md) | purchasing | 1 |
| [当前在职员工、当前部门与人数统计](topics/14_current_employee_department.md) | humanresources | 1 |
| [员工最近时薪、薪酬频次与部门平均值](topics/15_employee_hourly_pay.md) | humanresources | 1 |
| [关联路径、重复计算与 NULL 处理](topics/16_join_rules.md) | shared | 1 |
| [时间、币种、完整月份与缺失值约定](topics/17_time_currency_null.md) | shared | 1 |

## 文件用途

- `topics/`：17 个可独立阅读的知识主题，包含术语、公式、粒度、过滤条件、关联路径与适用边界。
- `sql/`：17 个完整 PostgreSQL 只读示例。固定时间通常采用覆盖较完整的 2024 年；替换时间时同步修改问题和口径。
- `rag_documents.jsonl`：34 条机器可读记录，17 条主题、17 条 SQL 示例，包含来源、版本、领域、别名、内容摘要和审核状态。
- `validation_report.md`：实际数据库只读执行结果及跨查询一致性检查。
- `evidence/schema_evidence.json`：68 张表的结构、注释和约束，以及不包含个人明细的汇总核对。
- `evidence/sql_validation.json`：示例技术验证的结构化结果，不含连接密码或业务明细。

## 已确认的技术事实

- 销售明细没有 linetotal；金额应按单价、折扣比例与数量计算。
- 采购头没有 totaldue；采购明细没有 linetotal/stockedqty；工单没有 stockedqty。
- 销售订单日期为 2022-05-30 至 2025-06-29；2025 年销售数据不完整。
- 客户个人关联和门店关联会重叠，不能默认互斥。
- 人员 SalesYTD 是样例存储字段；不能直接标成查询当天所属年度的动态业绩。
- rate 是时薪；payfrequency 不会将其自动变成月薪。

## 统一待确认清单

| 项目 | 草案如何处理 | 审核责任 |
|---|---|---|
| 默认销售额 | 商品折后金额 subtotal；含税运另列 totaldue | 销售/财务负责人确认 |
| 有效订单 | 示例明确使用已发货 status=5，不将其设成全局默认 | 销售负责人确认 |
| 日期归属 | 多数示例按订单日期；发货统计另用 shipdate | 业务负责人确认 |
| 币种与汇率 | 不自行标注人民币/美元；不擅自换算 | 财务负责人确认 |
| 退款/退货 | 没有确认数据来源，不从状态码自行推算 | 销售/财务负责人确认 |
| 客户互斥分类 | 明确存在重叠，示例仅采用门店优先显示名称 | 客户主数据负责人确认 |
| 配额完成率 | 不默认将所有历史配额相加 | 销售负责人确认 |
| 在售日期边界 | 示例采用停止日当天已停止的约定 | 商品负责人确认 |
| 库存预警 | 示例为记录库存 <= reorderpoint；不自动采购 | 库存负责人确认 |
| 工资与利润 | 仅记录字段和可确定计算，不声称月薪、净利润 | 人事/财务负责人确认 |
| 缺失值与补零 | 无订单月份可补零；无分母比率保留 NULL | 报表负责人确认 |

负责人和生效日期尚未指定；任何“待确认”规则都不能因 SQL 执行成功自动变成正式政策。

## RAG 记录约定

记录顶层为 `id/title/content/content_hash/metadata`。元数据包括 domain、knowledge_type、aliases、tables、source、version、dialect、review_status。
SQL 示例同时标注 sql_execution_verified 与 business_approved；前者代表能在当前库只读执行，后者本版均为 false。
当前所有条目 allowed_groups 先标 admin；这是将来检索器需要执行的资料访问约定，单靠文件字段不会产生访问控制。
资料已使用现有 BGE-M3 API 向量化；本次没有调用 DeepSeek 生成答案或运行完整问答评测。后续索引按稳定片段 ID 和内容摘要更新，未变内容复用原向量。
同一 SQL 记录附带完整相关定义，避免拆出示例后丢失状态、单位或时间口径；检索阶段应去重并控制上下文长度。

## 来源

- 本地 PostgreSQL：当前 `adventureworks` 的实际列、主外键、列注释和只读汇总，优先级高于原版示例结构。
- [Microsoft AdventureWorks 样例数据库说明](https://learn.microsoft.com/en-us/sql/samples/adventureworks-install-configure?view=sql-server-ver17)：用于确认样例来源及 OLTP/DW/LT 区别。
- [Microsoft 官方 OLTP 建库脚本](https://github.com/microsoft/sql-server-samples/blob/master/samples/databases/adventure-works/oltp-install-script/instawdb.sql)：辅助核对原版字段注释和派生公式；原版 SQL Server 语法及计算列不能直接套用到本地。
- 本资料的指标组织、SQL 与使用边界为针对当前环境重新编写的说明，没有将评测数据集 ground_truth_sql 批量导入知识库。
