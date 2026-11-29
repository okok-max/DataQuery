# 员工最近时薪、薪酬频次与部门平均值

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_15_employee_hourly_pay`
- 类型：`metric_definition`
- 业务域：`humanresources`
- 常见问法：薪资、工资、时薪、平均薪资、最近工资、月薪、年薪
- 审核状态：待业务负责人确认
- 涉及表：`humanresources.employeepayhistory`, `humanresources.employee`, `humanresources.employeedepartmenthistory`, `humanresources.department`

## 字段含义
employeepayhistory.rate 是小时薪酬标准（时薪），不能直接命名为月薪或年薪。
ratechangedate 是该薪酬变更生效时间；主键 `(businessentityid, ratechangedate)`。
payfrequency 取 1 表示按月发放、2 表示每两周发放，但它不会把 rate 的计价单位变成月薪或双周薪。
employee.salariedflag 是岗位薪酬类别标志，不足以计算实际全年支付工资。

## 最近记录与平均值
以人员为单位，按 ratechangedate 降序取最近一条，再计算部门平均时薪。
不能先平均所有历史 rate，也不能将 ratechangedate 最小值当作当前工资。
未来生效薪酬是否生效需由查询截点决定；下面按执行当天之前（含当天）的最近记录计算。
若要求固定历史日，薪酬截点和部门归属截点都应一同调整，不能继续用当前部门。
没有薪酬记录的人员应标注缺失；不要默认补 0 拉低平均值。
部门平均值为已匹配薪酬人员的简单算术平均，不是按工时加权的工资成本。

## 需要业务确认
工资计价币种、时薪转月薪/年薪的工时假设、加班奖金扣款、部门归属及历史截点。

## SQL 示例与验证状态

### 当前部门在职员工的最近时薪平均值，以及参与平均的人数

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

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
