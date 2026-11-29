-- 每个部门当前在职员工数，包括零人部门
-- 人数使用员工去重，部门展示包括零人部门。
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
