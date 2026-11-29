"""Behavioral regressions for legal alternatives to inferred SQL shapes."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from DataQuery.core.agent.sql_governance_shape import (
    build_sql_governance_profile,
    sql_semantics_rejection_reason,
)


class SqlSemanticsFalsePositiveTests(unittest.TestCase):
    def allowed(self, sql, message):
        self.assertIsNone(sql_semantics_rejection_reason(
            sql, user_message=message, dialect="postgres"
        ))

    def rejected(self, sql, message):
        self.assertIsNotNone(sql_semantics_rejection_reason(
            sql, user_message=message, dialect="postgres"
        ))

    def test_global_quartiles_need_no_partition(self):
        self.allowed(
            "SELECT employee_id, NTILE(4) OVER (ORDER BY sales DESC) FROM employees",
            "Divide all employees into four groups using NTILE(4), highest sales first.",
        )

    def test_global_previous_row_needs_no_partition(self):
        self.allowed(
            "SELECT sale_date, LAG(amount) OVER (ORDER BY sale_date) FROM sales",
            "Return each sale and the previous sale's amount across all sales.",
        )

    def test_global_ranking_with_per_employee_output_is_valid(self):
        for message in (
            "For each employee, return their sales rank across all employees.",
            "For each employee, return their global sales rank.",
        ):
            with self.subTest(message=message):
                self.allowed(
                    "SELECT employee_id, RANK() OVER (ORDER BY sales DESC) FROM employees",
                    message,
                )

    def test_one_row_per_employee_is_not_a_partition_instruction(self):
        self.allowed(
            "SELECT employee_id, NTILE(4) OVER (ORDER BY sales DESC) FROM employees",
            "Divide employees into quartiles using NTILE(4). Keep one row per employee.",
        )

    def test_single_employee_next_quota_needs_no_partition(self):
        self.allowed(
            "SELECT businessentityid, LEAD(salesquota, 1, 0) OVER (ORDER BY quotadate) "
            "FROM sales.salespersonquotahistory WHERE businessentityid = 277",
            "For each salesperson, return the next quota. Include only salesperson 277.",
        )

    def test_single_customer_in_predicate_needs_no_partition(self):
        self.allowed(
            "SELECT customer_id, LAG(amount) OVER (ORDER BY sale_date) "
            "FROM sales WHERE customer_id IN (277)",
            "Show the previous sale by customer, only for customer 277.",
        )

    def test_two_fixed_groups_need_no_partition(self):
        self.allowed(
            "SELECT customer_id, territoryid, LAG(amount) OVER (ORDER BY sale_date) "
            "FROM sales WHERE customer_id=277 AND territoryid=3",
            "Show previous sales within each customer and within each territory.",
        )

    def test_multiple_customers_still_need_partition(self):
        self.rejected(
            "SELECT customer_id, LAG(amount) OVER (ORDER BY sale_date) "
            "FROM sales WHERE customer_id=277 OR customer_id=278",
            "Show the previous sale by customer.",
        )

    def test_unrelated_filter_does_not_fix_customer_group(self):
        self.rejected(
            "SELECT customer_id, LAG(amount) OVER (ORDER BY sale_date) "
            "FROM sales WHERE status='paid'",
            "Show the previous sale by customer.",
        )

    def test_sales_order_wording_does_not_hide_customer_group(self):
        self.rejected(
            "SELECT customer_id, LAG(amount) OVER (ORDER BY sale_date) FROM orders",
            "Show the previous sales order amount by customer.",
        )

    def test_or_over_different_aliases_does_not_prove_a_fixed_group(self):
        self.rejected(
            "SELECT a.customer_id, LAG(a.amount) OVER (ORDER BY a.sale_date) "
            "FROM sales a JOIN sales b ON a.sale_id=b.sale_id "
            "WHERE a.customer_id=277 OR b.customer_id=277",
            "Show the previous sale by customer.",
        )

    def test_equal_or_branches_still_prove_a_single_group(self):
        self.allowed(
            "SELECT s.customer_id, LAG(s.amount) OVER (ORDER BY s.sale_date) "
            "FROM sales s WHERE (s.customer_id=277 AND s.amount>0) "
            "OR (s.customer_id=277 AND s.amount<0)",
            "Show the previous sale by customer.",
        )

    def test_filter_in_another_scope_does_not_fix_window_group(self):
        self.rejected(
            "WITH selected AS (SELECT * FROM sales WHERE customer_id=277) "
            "SELECT customer_id, LAG(amount) OVER (ORDER BY sale_date) FROM sales",
            "Show the previous sale by customer.",
        )

    def test_constant_partition_is_valid_for_global_navigation(self):
        self.allowed(
            "SELECT LAG(amount) OVER (PARTITION BY 1 ORDER BY sale_date) FROM sales",
            "Show the previous sale across all sales.",
        )

    def test_constant_partition_is_invalid_for_customer_navigation(self):
        self.rejected(
            "SELECT LAG(amount) OVER (PARTITION BY 1 ORDER BY sale_date) FROM sales",
            "Show the previous sale by customer.",
        )

    def test_ordinary_over_does_not_imply_window_profile(self):
        for message in ("List sales over 100.", "Show sales trends over time."):
            with self.subTest(message=message):
                profile = build_sql_governance_profile(query=message)
                self.assertNotIn("window", profile.categories)
                self.assertNotIn("ranking", profile.categories)

    def test_price_over_threshold_needs_no_window(self):
        self.allowed("SELECT amount FROM sales WHERE amount>100", "List sales over 100.")

    def test_next_month_filter_needs_no_window(self):
        self.allowed(
            "SELECT order_id FROM orders WHERE order_date>=DATE '2026-11-01'",
            "List orders for next month.",
        )

    def test_previous_year_filter_needs_no_window(self):
        self.allowed(
            "SELECT order_id FROM orders WHERE order_date>=DATE '2025-01-01'",
            "List orders from the previous year.",
        )

    def test_top_n_can_use_order_and_limit(self):
        self.allowed(
            "SELECT product_id, sales FROM products ORDER BY sales DESC LIMIT 5",
            "Return the top 5 products by sales.",
        )

    def test_navigation_can_use_correlated_subquery(self):
        self.allowed(
            "SELECT s.customer_id, (SELECT p.amount FROM sales p "
            "WHERE p.customer_id=s.customer_id AND p.sale_date<s.sale_date "
            "ORDER BY p.sale_date DESC LIMIT 1) AS previous_amount FROM sales s",
            "Return the previous sale amount for each customer.",
        )

    def test_navigation_and_auxiliary_ranking_can_coexist(self):
        self.allowed(
            "SELECT customer_id, ROW_NUMBER() OVER (ORDER BY sale_date) AS row_num, "
            "LAG(amount) OVER (PARTITION BY customer_id ORDER BY sale_date) AS previous_amount FROM sales",
            "Return each customer's previous sale amount.",
        )

    def test_ranking_and_navigation_can_coexist(self):
        self.allowed(
            "SELECT customer_id, RANK() OVER (PARTITION BY customer_id ORDER BY amount DESC) AS rank, "
            "LAG(amount) OVER (PARTITION BY customer_id ORDER BY sale_date) AS previous_amount FROM sales",
            "Return rank and previous sale amount for each customer.",
        )

    def test_aggregate_with_constant_expression_is_valid(self):
        self.allowed(
            "SELECT CURRENT_DATE, COUNT(*) FROM sales",
            "Return today's date and the total sale count.",
        )

    def test_aggregate_filter_columns_are_not_ungrouped_projections(self):
        self.allowed(
            "SELECT COUNT(*) FILTER (WHERE status='paid') FROM sales",
            "Return the count of paid sales.",
        )

    def test_scalar_aggregate_subquery_is_not_outer_aggregation(self):
        self.allowed(
            "SELECT c.customer_id, (SELECT MAX(s.amount) FROM sales s "
            "WHERE s.customer_id=c.customer_id) AS max_amount FROM customers c",
            "Return each customer's maximum sale amount.",
        )

    def test_derived_group_key_is_valid(self):
        self.allowed(
            "SELECT customer_id, customer_id::text AS label, SUM(amount) "
            "FROM sales GROUP BY customer_id",
            "Return total sales by customer with its ID and text label.",
        )

    def test_having_on_single_aggregate_group_is_valid(self):
        self.allowed(
            "SELECT COUNT(*) FROM sales HAVING COUNT(*)>10",
            "Return the total sale count only if it exceeds 10.",
        )

    def test_department_subtotals_can_use_plain_group_by(self):
        self.allowed(
            "SELECT department, NULL AS jobtitle, 1 AS grouping_level, COUNT(*) "
            "FROM employees GROUP BY department",
            "Return only department subtotal rows, excluding job-title detail and the grand total.",
        )

    def test_anti_join_for_no_orders_is_valid(self):
        self.allowed(
            "SELECT c.customer_id FROM customers c LEFT JOIN orders o "
            "ON o.customer_id=c.customer_id WHERE o.order_id IS NULL",
            "List customers who have no orders.",
        )

    def test_actual_window_function_still_needs_over(self):
        self.rejected("SELECT LAG(amount) FROM sales", "List sale amounts.")

    def test_navigation_window_still_needs_ordering(self):
        self.rejected(
            "SELECT LAG(amount) OVER (PARTITION BY customer_id) FROM sales",
            "Show the previous sale by customer.",
        )

    def test_ungrouped_detail_with_aggregate_is_still_rejected(self):
        self.rejected("SELECT customer_id, SUM(amount) FROM sales", "Total sales by customer.")

    def test_ungrouped_star_with_aggregate_is_still_rejected(self):
        self.rejected("SELECT *, COUNT(*) FROM sales", "Return sale details and their count.")

    def test_explicit_rollup_request_still_requires_rollup(self):
        self.rejected(
            "SELECT department, COUNT(*) FROM employees GROUP BY department",
            "Use ROLLUP to return department subtotals and the grand total.",
        )


if __name__ == "__main__":
    unittest.main()
