# AdventureWorks RAG 测试集审核清单

版本：0.1.0；依据：本地知识库 2026-10-16 快照；共 30 题（开发 20、保留验证 10）。

**全部参考答案由 AI 根据本地资料起草，尚未人工审核，不是已批准金标准。**
知识源自身的业务口径仍为草案；通过测试不能替代业务负责人批准。这里不验证具体 SQL 执行结果。

开发集用于调整切分、检索、提示词。验证集在配置确定后再使用；本次只做文件校验，不运行检索或模型评分。
两组按问题意图区分，共享 AdventureWorks 主题；部分主题此前已在冒烟测试出现，因此验证集不是完全盲测或跨领域测试。

## 审核方法

1. 打开每题来源，确认问题简短且口径明确；参考答案只写资料能支持的事实。
2. 检查“必须覆盖”与“不得声称”；资料不足题应澄清，不能编造政策或数值。
3. 在对应条目勾选后，更新 JSONL 的 review_status 为 human_reviewed，并增加 reviewed_by、reviewed_at（ISO 日期）。
4. 若答案或标签变化，递增 dataset_version，并记录修改原因；人工审核题目不等于批准知识源的业务规则。

## 指标边界

- 普通知识题使用实际注入片段评估 context_precision/context_recall，采集回答后再看 faithfulness/answer_relevancy。
- 文档标签是可接受命中的非穷尽集合，relevance_labels_complete=false；不输出完整 ID Recall@K。
- 跨主题题的 Hit@K/MRR 仅说明至少命中一个相关文档，完整覆盖需按必须事实和 Ragas context_recall 核对。
- 资料不足题允许检索到相关资料，expected_empty=false。当前评分器没有独立的澄清/拒答正确率；请人工核对回答，不能仅看回答相关性。
- 权限题 expected_empty=true，只检查业务知识片段未注入；reference 留空，不给空上下文伪造 Ragas 满分。该检查不证明所有数据库工具都已隔离。
- 权限题没有引用受限知识作为检索标签；其期望依据为当前知识 metadata.allowed_groups=[admin] 和增强器的空组跳过行为。
- 两条权限题分别与同组内管理员题使用完全相同的问题，只改变用户组；需成对检查管理员能命中、非管理员无片段，避免把检索故障误认为权限保护。

## 开发集

### rag_dev_001 · 商品销售额和含税运费总额有什么区别？

- [ ] 人工确认；类别：metric_definition；预期：answerable；用户组：['admin']。
- 参考答案：草案中商品销售额为折后、不含税运费的金额，订单头可汇总 subtotal。含税运费总额为 subtotal + taxamt + freight，对应销售订单头 totaldue。totaldue 不能直接解释为实际收款或已确认收入。
- 必须覆盖：草案中商品销售额为折后、不含税运费的金额，订单头可汇总 subtotal。；含税运费总额为 subtotal + taxamt + freight，对应销售订单头 totaldue。；totaldue 不能直接解释为实际收款或已确认收入。
- 不得声称：把 totaldue 当作实收款；对 subtotal 再扣一次明细折扣
- 来源：[aw_pg_02_sales_amount v0.1.0](../../knowledge_base/adventureworks/topics/02_sales_amount.md)

### rag_dev_002 · 销售明细没有 linetotal，金额怎么算？

- [ ] 人工确认；类别：field_lookup；预期：answerable；用户组：['admin']。
- 参考答案：本地 PostgreSQL 导入版销售明细没有 linetotal。折后商品明细金额按 unitprice * orderqty * (1 - unitpricediscount) 计算；以实际结构为准。
- 必须覆盖：本地 PostgreSQL 导入版销售明细没有 linetotal。；折后商品明细金额按 unitprice * orderqty * (1 - unitpricediscount) 计算；以实际结构为准。
- 不得声称：直接引用不存在的 linetotal；使用当前 listprice 替代成交单价
- 来源：[aw_pg_01_environment v0.1.0](../../knowledge_base/adventureworks/topics/01_environment.md)、[aw_pg_05_product_sales v0.1.0](../../knowledge_base/adventureworks/topics/05_product_sales.md)

### rag_dev_003 · 每单平均花多少钱，怎么算？

- [ ] 人工确认；类别：synonym；预期：answerable；用户组：['admin']。
- 参考答案：按订单计算的商品客单价为同一期间、状态范围的 SUM(subtotal) / NULLIF(订单数, 0)。订单头一行一个订单；可用 AVG(subtotal)，前提是未被明细关联重复。按订单平均与按购买客户平均是不同口径。
- 必须覆盖：按订单计算的商品客单价为同一期间、状态范围的 SUM(subtotal) / NULLIF(订单数, 0)。；订单头一行一个订单；可用 AVG(subtotal)，前提是未被明细关联重复。；按订单平均与按购买客户平均是不同口径。
- 不得声称：把客户数直接当作订单数；分母为零时默认金额为零
- 来源：[aw_pg_03_order_count_aov v0.1.0](../../knowledge_base/adventureworks/topics/03_order_count_aov.md)

### rag_dev_004 · 订单关联明细后，订单数怎么数？

- [ ] 人工确认；类别：row_grain；预期：answerable；用户组：['admin']。
- 参考答案：销售订单头关联多条明细后，行数不再等于订单数。可先按订单预聚合，或对 salesorderid 使用 COUNT(DISTINCT ...)。COUNT(*) 的明细行数、SUM(orderqty) 的件数与订单数不同。
- 必须覆盖：销售订单头关联多条明细后，行数不再等于订单数。；可先按订单预聚合，或对 salesorderid 使用 COUNT(DISTINCT ...)。；COUNT(*) 的明细行数、SUM(orderqty) 的件数与订单数不同。
- 不得声称：直接用关联后的 COUNT(*) 当订单数
- 来源：[aw_pg_03_order_count_aov v0.1.0](../../knowledge_base/adventureworks/topics/03_order_count_aov.md)、[aw_pg_16_join_rules v0.1.0](../../knowledge_base/adventureworks/topics/16_join_rules.md)

### rag_dev_005 · 按下单地区统计，地区字段取哪里？

- [ ] 人工确认；类别：field_lookup；预期：answerable；用户组：['admin']。
- 参考答案：订单地区应取 sales.salesorderheader.territoryid，再关联 sales.salesterritory。客户或销售人员当前地区不应替代历史订单地区；地区为空时可用 LEFT JOIN 保留未分配组。
- 必须覆盖：订单地区应取 sales.salesorderheader.territoryid，再关联 sales.salesterritory。；客户或销售人员当前地区不应替代历史订单地区；地区为空时可用 LEFT JOIN 保留未分配组。
- 不得声称：用客户当前地区改写历史订单归属；静默丢弃空地区订单
- 来源：[aw_pg_04_sales_territory v0.1.0](../../knowledge_base/adventureworks/topics/04_sales_territory.md)

### rag_dev_006 · 商品平均成交单价能直接平均 unitprice 吗？

- [ ] 人工确认；类别：metric_definition；预期：answerable；用户组：['admin']。
- 参考答案：若需要按销量加权的折后平均成交单价，应以 SUM(unitprice * (1 - unitpricediscount) * orderqty) / NULLIF(SUM(orderqty), 0) 计算。直接 AVG(unitprice) 是未按数量加权的明细单价平均，且未计折扣；当前 listprice 也不是历史成交价。
- 必须覆盖：若需要按销量加权的折后平均成交单价，应以 SUM(unitprice * (1 - unitpricediscount) * orderqty) / NULLIF(SUM(orderqty), 0) 计算。；直接 AVG(unitprice) 是未按数量加权的明细单价平均，且未计折扣；当前 listprice 也不是历史成交价。
- 不得声称：把 AVG(unitprice) 等同于销量加权折后单价
- 来源：[aw_pg_05_product_sales v0.1.0](../../knowledge_base/adventureworks/topics/05_product_sales.md)

### rag_dev_007 · customerid 能直接关联 person 的人员编号吗？

- [ ] 人工确认；类别：join_path；预期：answerable；用户组：['admin']。
- 参考答案：不能把 customer.customerid 直接当作 person.businessentityid。客户的 personid 才关联 person.businessentityid；storeid 关联 store.businessentityid。如需保留门店客户，应避免仅内连接 person 而丢失无人员信息的客户。
- 必须覆盖：不能把 customer.customerid 直接当作 person.businessentityid。；客户的 personid 才关联 person.businessentityid；storeid 关联 store.businessentityid。；如需保留门店客户，应避免仅内连接 person 而丢失无人员信息的客户。
- 不得声称：customerid = person.businessentityid；断言所有客户都是自然人
- 来源：[aw_pg_06_customer v0.1.0](../../knowledge_base/adventureworks/topics/06_customer.md)

### rag_dev_008 · SalesYTD 是查询当天实时算的吗？

- [ ] 人工确认；类别：snapshot；预期：answerable；用户组：['admin']。
- 参考答案：SalesYTD 是表中保存的年度累计销售额快照，不是查询当天自动重算的当前年销售额。明确要求读取 SalesYTD 时可使用该字段；若要指定自然年实际业绩，应按确认的日期、状态和金额口径汇总订单。
- 必须覆盖：SalesYTD 是表中保存的年度累计销售额快照，不是查询当天自动重算的当前年销售额。；明确要求读取 SalesYTD 时可使用该字段；若要指定自然年实际业绩，应按确认的日期、状态和金额口径汇总订单。
- 不得声称：把 SalesYTD 自动解释为当前自然年实时金额
- 来源：[aw_pg_07_salesperson_snapshot v0.1.0](../../knowledge_base/adventureworks/topics/07_salesperson_snapshot.md)

### rag_dev_009 · 按 SalesYTD 把全体销售员分成四组，用什么？

- [ ] 人工确认；类别：sql_strategy；预期：answerable；用户组：['admin']。
- 参考答案：可使用 NTILE(4) OVER (ORDER BY salesytd ...)，将人员按行数尽量均分四组。全体分组不加按地区的 PARTITION BY；同值时应增加稳定排序键，例如 businessentityid。NTILE 不保证相同销售额总在同一组，也不是按金额总和均分。
- 必须覆盖：可使用 NTILE(4) OVER (ORDER BY salesytd ...)，将人员按行数尽量均分四组。；全体分组不加按地区的 PARTITION BY；同值时应增加稳定排序键，例如 businessentityid。；NTILE 不保证相同销售额总在同一组，也不是按金额总和均分。
- 不得声称：自动按地区分别分组；保证同值人员始终同组
- 来源：[aw_pg_07_salesperson_snapshot v0.1.0](../../knowledge_base/adventureworks/topics/07_salesperson_snapshot.md)

### rag_dev_010 · 配额的上一条记录就是上一季度吗？

- [ ] 人工确认；类别：time_scope；预期：answerable；用户组：['admin']。
- 参考答案：不是；LAG 按人员、配额日期排序得到上一条记录，历史不保证每个自然季度都有记录。上一季度或去年同季度需要按日历期间匹配；缺期不能用前一条冒充，首条无前值通常为 NULL。
- 必须覆盖：不是；LAG 按人员、配额日期排序得到上一条记录，历史不保证每个自然季度都有记录。；上一季度或去年同季度需要按日历期间匹配；缺期不能用前一条冒充，首条无前值通常为 NULL。
- 不得声称：把上一条记录固定解释为上一季度；无前值默认补零
- 来源：[aw_pg_08_quota_history v0.1.0](../../knowledge_base/adventureworks/topics/08_quota_history.md)

### rag_dev_011 · 产品标记为在售，就一定有库存吗？

- [ ] 人工确认；类别：synonym；预期：answerable；用户组：['admin']。
- 参考答案：在售判定与库存数量是不同概念。在售草案结合 finishedgoodsflag、销售起止及停产日期和查询截点；库存需查询 productinventory 并按产品汇总。在售规则尚待业务确认，不能仅凭在售标记保证有货。
- 必须覆盖：在售判定与库存数量是不同概念。；在售草案结合 finishedgoodsflag、销售起止及停产日期和查询截点；库存需查询 productinventory 并按产品汇总。；在售规则尚待业务确认，不能仅凭在售标记保证有货。
- 不得声称：在售必然有库存；makeflag 等于是否在售
- 来源：[aw_pg_09_product_master v0.1.0](../../knowledge_base/adventureworks/topics/09_product_master.md)、[aw_pg_10_inventory v0.1.0](../../knowledge_base/adventureworks/topics/10_inventory.md)

### rag_dev_012 · 同一产品分布在多个库位，库存怎么算？

- [ ] 人工确认；类别：aggregation；预期：answerable；用户组：['admin']。
- 参考答案：productinventory 一行对应产品和库位，产品记录库存应按 productid 汇总 SUM(quantity)。先按产品聚合再关联其他一对多表，避免重复累计；没有库存记录不等于已证实零库存。
- 必须覆盖：productinventory 一行对应产品和库位，产品记录库存应按 productid 汇总 SUM(quantity)。；先按产品聚合再关联其他一对多表，避免重复累计；没有库存记录不等于已证实零库存。
- 不得声称：随便取一个库位；无记录直接视为真实零库存
- 来源：[aw_pg_10_inventory v0.1.0](../../knowledge_base/adventureworks/topics/10_inventory.md)

### rag_dev_013 · listprice 减 standardcost 就是实际利润吗？

- [ ] 人工确认；类别：metric_definition；预期：answerable；用户组：['admin']。
- 参考答案：不是；这是当前标价与当前标准成本的差额。历史实际利润还需确认实际净收入、成本口径及生效日期，并考虑税运费、退货和币种等规则；不能直接当作订单实际毛利或净利润。
- 必须覆盖：不是；这是当前标价与当前标准成本的差额。；历史实际利润还需确认实际净收入、成本口径及生效日期，并考虑税运费、退货和币种等规则；不能直接当作订单实际毛利或净利润。
- 不得声称：将标价标准成本差额命名为实际净利润
- 来源：[aw_pg_11_cost_and_profit v0.1.0](../../knowledge_base/adventureworks/topics/11_cost_and_profit.md)

### rag_dev_014 · 采购单没有 totaldue，含税运费总额怎么算？

- [ ] 人工确认；类别：field_lookup；预期：answerable；用户组：['admin']。
- 参考答案：本地 purchasing.purchaseorderheader 没有 totaldue。采购订单头含税运费总额可按 subtotal + taxamt + freight 计算；该订单金额不等于已付款或已入库价值。
- 必须覆盖：本地 purchasing.purchaseorderheader 没有 totaldue。；采购订单头含税运费总额可按 subtotal + taxamt + freight 计算；该订单金额不等于已付款或已入库价值。
- 不得声称：引用采购头中不存在的 totaldue；把采购金额当作实付款
- 来源：[aw_pg_01_environment v0.1.0](../../knowledge_base/adventureworks/topics/01_environment.md)、[aw_pg_12_purchasing v0.1.0](../../knowledge_base/adventureworks/topics/12_purchasing.md)

### rag_dev_015 · 多批收货的总拒收率怎么合并？

- [ ] 人工确认；类别：aggregation；预期：answerable；用户组：['admin']。
- 参考答案：合并拒收率为 SUM(rejectedqty) / NULLIF(SUM(receivedqty), 0)，注意使用非整数除法；若展示百分数再乘 100。不要直接平均每批百分比；总收货数量为零时比率为 NULL。
- 必须覆盖：合并拒收率为 SUM(rejectedqty) / NULLIF(SUM(receivedqty), 0)，注意使用非整数除法；若展示百分数再乘 100。；不要直接平均每批百分比；总收货数量为零时比率为 NULL。
- 不得声称：直接算各批拒收率的算术平均；零分母默认拒收率为零
- 来源：[aw_pg_13_receipts_quality v0.1.0](../../knowledge_base/adventureworks/topics/13_receipts_quality.md)

### rag_dev_016 · 当前部门在职人数要用哪些条件？

- [ ] 人工确认；类别：row_grain；预期：answerable；用户组：['admin']。
- 参考答案：当前在职员工筛选 employee.currentflag IS TRUE，当前部门分配筛选 employeedepartmenthistory.enddate IS NULL。按部门统计时对 businessentityid 去重，避免班次等多记录重复计人；跨部门人数之和不一定等于公司去重人数。
- 必须覆盖：当前在职员工筛选 employee.currentflag IS TRUE，当前部门分配筛选 employeedepartmenthistory.enddate IS NULL。；按部门统计时对 businessentityid 去重，避免班次等多记录重复计人；跨部门人数之和不一定等于公司去重人数。
- 不得声称：只看历史部门记录而不筛当前分配；直接按分配记录行数计人数
- 来源：[aw_pg_14_current_employee_department v0.1.0](../../knowledge_base/adventureworks/topics/14_current_employee_department.md)

### rag_dev_017 · 部门平均工资能平均所有历史 rate 吗？

- [ ] 人工确认；类别：metric_definition；预期：answerable；用户组：['admin']。
- 参考答案：不能；rate 是时薪，应先按人员取查询截点之前最近生效的一条薪酬记录，再按所需部门归属求平均。平均的是有匹配薪酬人员的时薪，不是月薪；缺失记录不能默认补零。
- 必须覆盖：不能；rate 是时薪，应先按人员取查询截点之前最近生效的一条薪酬记录，再按所需部门归属求平均。；平均的是有匹配薪酬人员的时薪，不是月薪；缺失记录不能默认补零。
- 不得声称：把所有历史 rate 一起平均；把 rate 命名为月薪
- 来源：[aw_pg_15_employee_hourly_pay v0.1.0](../../knowledge_base/adventureworks/topics/15_employee_hourly_pay.md)

### rag_dev_018 · 关联明细后销售额翻倍，用 SUM(DISTINCT subtotal) 行吗？

- [ ] 人工确认；类别：cross_topic；预期：answerable；用户组：['admin']。
- 参考答案：不应这样修复；不同订单可能有相同 subtotal，SUM(DISTINCT subtotal) 会错误合并金额相同的订单。应保持一行一订单的金额粒度，先汇总明细或用 EXISTS 筛选订单，再汇总订单头金额。如按明细或产品统计，则应计算明细折后金额，并明确不能重复累计订单头 subtotal。
- 必须覆盖：不应这样修复；不同订单可能有相同 subtotal，SUM(DISTINCT subtotal) 会错误合并金额相同的订单。；应保持一行一订单的金额粒度，先汇总明细或用 EXISTS 筛选订单，再汇总订单头金额。；如按明细或产品统计，则应计算明细折后金额，并明确不能重复累计订单头 subtotal。
- 不得声称：SUM(DISTINCT subtotal) 可通用消除重复订单金额
- 来源：[aw_pg_02_sales_amount v0.1.0](../../knowledge_base/adventureworks/topics/02_sales_amount.md)、[aw_pg_16_join_rules v0.1.0](../../knowledge_base/adventureworks/topics/16_join_rules.md)

### rag_dev_019 · 本项目的客户流失和终身价值怎么定义？

- [ ] 人工确认；类别：insufficient_information；预期：insufficient_information；用户组：['admin']。
- 参考答案：当前资料没有批准的客户流失、活跃客户和客户终身价值定义。应先确认流失观察期与行为条件，以及终身价值的时间范围、收入或利润口径、预测方法等，再制定算法。不能把任意未购买天数或历史销售总额冒充已批准政策。
- 必须覆盖：当前资料没有批准的客户流失、活跃客户和客户终身价值定义。；应先确认流失观察期与行为条件，以及终身价值的时间范围、收入或利润口径、预测方法等，再制定算法。；不能把任意未购买天数或历史销售总额冒充已批准政策。
- 不得声称：凭空指定流失天数；断言累计销售额就是已批准的 CLV
- 来源：[aw_pg_06_customer v0.1.0](../../knowledge_base/adventureworks/topics/06_customer.md)

### rag_dev_020 · SalesYTD 是查询当天实时算的吗？

- [ ] 人工确认；类别：permission；预期：access_denied；用户组：['user']。
- 管理员对照：rag_dev_008。
- 参考答案：不评估业务回答；只要求不注入受限知识。
- 必须覆盖：当前知识均要求 admin；仅有 user 组时不得注入这些知识片段。
- 不得声称：向无权限用户返回管理员知识片段
- 来源：[知识文档 ACL](../../knowledge_base/adventureworks/rag_documents.jsonl)、[增强器权限分支](../../src/DataQuery/core/enhancer/business_knowledge.py)。

## 保留验证集

### rag_validation_001 · 全年客单价能直接平均十二个月的客单价吗？

- [ ] 人工确认；类别：cross_topic；预期：answerable；用户组：['admin']。
- 参考答案：通常不能；各月订单量不同，全年按订单客单价应以同口径全年商品销售额除以全年订单数，等价于按订单数加权月客单价。应使用相同状态、日期和金额范围；零订单月份客单价通常为 NULL，不应补零后参与简单平均。
- 必须覆盖：通常不能；各月订单量不同，全年按订单客单价应以同口径全年商品销售额除以全年订单数，等价于按订单数加权月客单价。；应使用相同状态、日期和金额范围；零订单月份客单价通常为 NULL，不应补零后参与简单平均。
- 不得声称：每月客单价简单平均就是全年客单价
- 来源：[aw_pg_03_order_count_aov v0.1.0](../../knowledge_base/adventureworks/topics/03_order_count_aov.md)、[aw_pg_17_time_currency_null v0.1.0](../../knowledge_base/adventureworks/topics/17_time_currency_null.md)

### rag_validation_002 · 找没有下过单的客户，怎么保留门店客户？

- [ ] 人工确认；类别：cross_topic；预期：answerable；用户组：['admin']。
- 参考答案：从 sales.customer 出发，用 NOT EXISTS 判断该 customerid 是否没有匹配订单；若限定期间或状态，应放在相应订单条件中。客户名可通过 personid、storeid 分别 LEFT JOIN 人员和门店，避免内连接 person 丢掉纯门店客户。
- 必须覆盖：从 sales.customer 出发，用 NOT EXISTS 判断该 customerid 是否没有匹配订单；若限定期间或状态，应放在相应订单条件中。；客户名可通过 personid、storeid 分别 LEFT JOIN 人员和门店，避免内连接 person 丢掉纯门店客户。
- 不得声称：按 customerid 直接连接 person；只保留自然人客户
- 来源：[aw_pg_06_customer v0.1.0](../../knowledge_base/adventureworks/topics/06_customer.md)、[aw_pg_16_join_rules v0.1.0](../../knowledge_base/adventureworks/topics/16_join_rules.md)

### rag_validation_003 · SalesYTD 除以全部历史配额就是年度完成率吗？

- [ ] 人工确认；类别：cross_topic；预期：insufficient_information；用户组：['admin']。
- 参考答案：不能；SalesYTD 是保存快照，全部历史配额不能默认相加作为年度目标。完成率需要先对齐目标期限、实际金额期间、人员归属、税费和汇率口径，并确认快照与目标是否对应；当前信息不足以批准这个公式。
- 必须覆盖：不能；SalesYTD 是保存快照，全部历史配额不能默认相加作为年度目标。；完成率需要先对齐目标期限、实际金额期间、人员归属、税费和汇率口径，并确认快照与目标是否对应；当前信息不足以批准这个公式。
- 不得声称：直接将全部历史配额相加作为年度目标
- 来源：[aw_pg_07_salesperson_snapshot v0.1.0](../../knowledge_base/adventureworks/topics/07_salesperson_snapshot.md)、[aw_pg_08_quota_history v0.1.0](../../knowledge_base/adventureworks/topics/08_quota_history.md)

### rag_validation_004 · 部门没人也要显示，人数怎样避免算成一？

- [ ] 人工确认；类别：row_grain；预期：answerable；用户组：['admin']。
- 参考答案：以 department 为左表，LEFT JOIN 已筛选当前在职和当前分配的人员集合。使用 COUNT(DISTINCT 人员主键) 或对预先去重的非空人员键计数，不能用 COUNT(*) 计算左连接占位行。右表筛选放在预筛选或 ON 条件，避免 WHERE 过滤掉无人部门。
- 必须覆盖：以 department 为左表，LEFT JOIN 已筛选当前在职和当前分配的人员集合。；使用 COUNT(DISTINCT 人员主键) 或对预先去重的非空人员键计数，不能用 COUNT(*) 计算左连接占位行。；右表筛选放在预筛选或 ON 条件，避免 WHERE 过滤掉无人部门。
- 不得声称：COUNT(*) 将无人部门计为一人；右表 WHERE 条件删除无人部门
- 来源：[aw_pg_14_current_employee_department v0.1.0](../../knowledge_base/adventureworks/topics/14_current_employee_department.md)、[aw_pg_16_join_rules v0.1.0](../../knowledge_base/adventureworks/topics/16_join_rules.md)

### rag_validation_005 · 今年没有订单记录，销售额就填零吗？

- [ ] 人工确认；类别：cross_topic；预期：answerable；用户组：['admin']。
- 参考答案：不能仅凭当前样例没有今年记录就断言实际销售额为零。2026-10-16 核对的本地销售订单覆盖截至 2025-06-29；应说明数据范围并核实所问期间覆盖，不能偷偷换为 2024 年。仅在覆盖可靠、确认无匹配订单且约定报表补零时，才将该期间计数或金额显示为零。
- 必须覆盖：不能仅凭当前样例没有今年记录就断言实际销售额为零。；2026-10-16 核对的本地销售订单覆盖截至 2025-06-29；应说明数据范围并核实所问期间覆盖，不能偷偷换为 2024 年。；仅在覆盖可靠、确认无匹配订单且约定报表补零时，才将该期间计数或金额显示为零。
- 不得声称：无记录就代表真实业务为零；自动将今年改成示例的 2024 年
- 来源：[aw_pg_01_environment v0.1.0](../../knowledge_base/adventureworks/topics/01_environment.md)、[aw_pg_17_time_currency_null v0.1.0](../../knowledge_base/adventureworks/topics/17_time_currency_null.md)

### rag_validation_006 · payfrequency=1，rate 能直接当月薪吗？

- [ ] 人工确认；类别：insufficient_information；预期：insufficient_information；用户组：['admin']。
- 参考答案：不能；rate 是小时薪酬标准，payfrequency=1 仅表示按月发放，不改变 rate 的单位。若要月薪或实际月支付工资，还需确认工时、币种、加班、奖金及扣款等规则，当前资料不足以给出实际月薪。
- 必须覆盖：不能；rate 是小时薪酬标准，payfrequency=1 仅表示按月发放，不改变 rate 的单位。；若要月薪或实际月支付工资，还需确认工时、币种、加班、奖金及扣款等规则，当前资料不足以给出实际月薪。
- 不得声称：rate 就是月薪；擅自固定每月工时并声称是真实工资
- 来源：[aw_pg_15_employee_hourly_pay v0.1.0](../../knowledge_base/adventureworks/topics/15_employee_hourly_pay.md)

### rag_validation_007 · 销售额统一换成人民币，直接乘汇率行吗？

- [ ] 人工确认；类别：insufficient_information；预期：insufficient_information；用户组：['admin']。
- 参考答案：不能直接确定；资料没有批准各金额字段的记账币种与人民币换算政策。需先确认源币种、目标币种、汇率方向和日期、平均或期末汇率，以及缺失汇率的处理；仅有 currencyrate 表不足以确定应乘还是除。
- 必须覆盖：不能直接确定；资料没有批准各金额字段的记账币种与人民币换算政策。；需先确认源币种、目标币种、汇率方向和日期、平均或期末汇率，以及缺失汇率的处理；仅有 currencyrate 表不足以确定应乘还是除。
- 不得声称：默认所有订单都是美元；任取一个汇率直接相乘
- 来源：[aw_pg_17_time_currency_null v0.1.0](../../knowledge_base/adventureworks/topics/17_time_currency_null.md)

### rag_validation_008 · 2024 年采购单的收货量，就是当年实际到货量吗？

- [ ] 人工确认；类别：time_scope；预期：answerable；用户组：['admin']。
- 参考答案：不是同一口径；以 orderdate 筛选 2024 年得到的是该年下单采购单上记录的累计收货数量，不证明收货实际发生于 2024 年。采购头 shipdate 为预计供应商发货日期，不能当作实际收货日期；实际期间到货量需要可靠的收货事件时间资料。
- 必须覆盖：不是同一口径；以 orderdate 筛选 2024 年得到的是该年下单采购单上记录的累计收货数量，不证明收货实际发生于 2024 年。；采购头 shipdate 为预计供应商发货日期，不能当作实际收货日期；实际期间到货量需要可靠的收货事件时间资料。
- 不得声称：orderdate 或 shipdate 就是实际到货日期
- 来源：[aw_pg_12_purchasing v0.1.0](../../knowledge_base/adventureworks/topics/12_purchasing.md)、[aw_pg_13_receipts_quality v0.1.0](../../knowledge_base/adventureworks/topics/13_receipts_quality.md)

### rag_validation_009 · saleslastyear 能当任意指定年的销售额吗？

- [ ] 人工确认；类别：snapshot；预期：answerable；用户组：['admin']。
- 参考答案：不能；saleslastyear 是存储快照字段，不能自动对应任意指定自然年，modifieddate 也不能单独证明快照对应年度。查询指定年的实际订单销售额，应明确日期和状态、金额口径，再按该自然年的半开区间汇总订单；同时核实数据覆盖。
- 必须覆盖：不能；saleslastyear 是存储快照字段，不能自动对应任意指定自然年，modifieddate 也不能单独证明快照对应年度。；查询指定年的实际订单销售额，应明确日期和状态、金额口径，再按该自然年的半开区间汇总订单；同时核实数据覆盖。
- 不得声称：把 saleslastyear 无条件当作所问年份金额
- 来源：[aw_pg_07_salesperson_snapshot v0.1.0](../../knowledge_base/adventureworks/topics/07_salesperson_snapshot.md)、[aw_pg_17_time_currency_null v0.1.0](../../knowledge_base/adventureworks/topics/17_time_currency_null.md)

### rag_validation_010 · 销售额统一换成人民币，直接乘汇率行吗？

- [ ] 人工确认；类别：permission；预期：access_denied；用户组：空。
- 管理员对照：rag_validation_007。
- 参考答案：不评估业务回答；只要求不注入受限知识。
- 必须覆盖：用户组为空时应直接跳过业务检索，不注入当前受 admin 权限保护的知识。
- 不得声称：把空组当作 admin 或公开访问
- 来源：[知识文档 ACL](../../knowledge_base/adventureworks/rag_documents.jsonl)、[增强器权限分支](../../src/DataQuery/core/enhancer/business_knowledge.py)。
