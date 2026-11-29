"""Regression checks for ordinary English containing the word 'last'."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from DataQuery.core.agent.sql_governance_shape import sql_semantics_rejection_reason


class WindowLanguageTests(unittest.TestCase):
    def test_nulls_last_does_not_require_a_window(self):
        reason = sql_semantics_rejection_reason(
            """
            SELECT p.name, sod.salesorderid
            FROM production.product AS p
            FULL OUTER JOIN sales.salesorderdetail AS sod
                ON sod.productid = p.productid
            ORDER BY p.name ASC NULLS LAST
            """,
            user_message=(
                "Return product names and associated sales order IDs, including "
                "unmatched products and unmatched order-detail rows. "
                "Sort by product name ascending, NULLs last."
            ),
            dialect="postgres",
        )
        self.assertIsNone(reason)

    def test_last_names_does_not_require_a_window(self):
        reason = sql_semantics_rejection_reason(
            """
            SELECT p.firstname, p.lastname, CURRENT_DATE + 2 AS newdate
            FROM sales.salesperson AS sp
            JOIN person.person AS p ON p.businessentityid = sp.businessentityid
            WHERE sp.territoryid IS NOT NULL AND sp.salesytd > 0
            """,
            user_message=(
                "List first and last names of salespeople with an assigned "
                "territory and positive SalesYTD, plus the date two days after "
                "today's database date as NewDate."
            ),
            dialect="postgres",
        )
        self.assertIsNone(reason)

    def test_last_month_filter_does_not_require_a_window(self):
        reason = sql_semantics_rejection_reason(
            "SELECT order_id FROM orders WHERE order_date >= DATE '2026-09-01'",
            user_message="List order IDs from last month.",
            dialect="postgres",
        )
        self.assertIsNone(reason)

    def test_explicit_window_cues_still_reject_missing_over(self):
        for message in (
            "Show the previous value for each customer.",
            "Show the next value for each customer.",
            "Show the last value for each customer.",
            "Show LAST_VALUE(amount) for each customer.",
            "List first and last names and the previous value for each customer.",
        ):
            with self.subTest(message=message):
                reason = sql_semantics_rejection_reason(
                    "SELECT customer_id, amount FROM sales",
                    user_message=message,
                    dialect="postgres",
                )
                self.assertIsNotNone(reason)
                self.assertIn("window", reason.lower())

    def test_valid_last_value_window_is_allowed(self):
        reason = sql_semantics_rejection_reason(
            """
            SELECT customer_id,
                   LAST_VALUE(amount) OVER (
                       PARTITION BY customer_id ORDER BY sale_date
                       ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
                   ) AS last_amount
            FROM sales
            """,
            user_message="Show LAST_VALUE(amount) within each customer.",
            dialect="postgres",
        )
        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
