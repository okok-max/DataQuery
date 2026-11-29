-- 当前部门在职员工的最近时薪平均值，以及参与平均的人数
-- 薪酬只输出部门聚合，不导出个人工资值；人数表示有薪酬记录的参与人员。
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
