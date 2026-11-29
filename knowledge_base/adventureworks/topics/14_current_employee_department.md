# 当前在职员工、当前部门与人数统计

> 版本 0.1.0 · 核对日期 2026-10-16 · PostgreSQL 本地导入版

- 知识 ID：`aw_pg_14_current_employee_department`
- 类型：`metric_definition`
- 业务域：`humanresources`
- 常见问法：员工数、在职人数、当前部门、部门人数、员工调动、人员编制
- 审核状态：待业务负责人确认
- 涉及表：`humanresources.employee`, `humanresources.employeedepartmenthistory`, `humanresources.department`, `person.person`

## 身份与当前状态
员工唯一标识 employee.businessentityid，与 person.person.businessentityid 关联姓名。
employee.currentflag IS TRUE 表示主表当前在职/活跃标志，不使用任职历史 enddate 是否为空替代它。
employeedepartmenthistory.enddate IS NULL 表示当前部门任职记录，历史部门记录不计入当前部门人数。
本地员工 290 人、当前部门任职记录 290 条且覆盖 290 个不同员工；这里只是当前数据观察。

## 计数规则
当前在职人数：employee 上按 currentflag 过滤后计数。
当前部门在职人数：当前部门任职 + 在职标志，以员工去重计数。
部门历史表包含班次 shiftid；未来一个员工可能有多条当前记录，不能默认任职记录数等于人数。
若员工归属多个部门，各部门人数之和不一定等于公司去重人数。
部门表 LEFT JOIN 人数聚合可保留没有当前员工的部门，显示 0。

## 历史查询边界
“某一天在职人数”需要确认离职事件或状态历史；不能用当前 currentflag 回推。
部门历史 startdate/enddate 可用于任职时段分析，但结束日是否计入需统一约定。
岗位 jobtitle 与部门名称属于不同维度；“最新入职”按 hiredate，“最近调动”按任职 startdate。

## SQL 示例与验证状态

### 每个部门当前在职员工数，包括零人部门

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

## 证据与维护

本地表、列、列注释、实际外键及汇总核对见 [结构证据](../evidence/schema_evidence.json)；SQL 执行与一致性检查见 [验证报告](../validation_report.md)。
注释与实际列/约束冲突时以实际结构为准。业务范围、日期、币种、状态筛选、展示约定变化时应修订版本。
