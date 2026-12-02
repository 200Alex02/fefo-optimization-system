"""Regression checks for defects D01–D03 described in the coursework."""
from datetime import date
import unittest
from fastapi.testclient import TestClient
from app.main import app, repository
from app.fefo_service import Batch, ProductionDemand, calculate_fefo_plan


class RegressionTests(unittest.TestCase):
    def setUp(self):
        repository.clear_plans()
        self.client = TestClient(app)
        self.payload = dict(period_start='2026-09-19', period_end='2026-09-20', production_line='all', order_count=3)

    def test_expired_batches_cannot_cover_demand(self):
        result = calculate_fefo_plan([ProductionDemand('P', 'M', 10)], [Batch('OLD', 'M', 10, 'A', date(2026, 9, 18))], date(2026, 9, 19))
        self.assertEqual(result['recommendations'], [])
        self.assertEqual(result['shortages'][0]['missing_volume'], '10 кг')

    def test_expiry_on_planning_date_is_allowed(self):
        result = calculate_fefo_plan([ProductionDemand('P', 'M', 10)], [Batch('TODAY', 'M', 10, 'A', date(2026, 9, 19))], date(2026, 9, 19))
        self.assertEqual(result['recommendations'][0]['batch'], 'TODAY')
        self.assertEqual(result['conflicts'], 0)

    def test_expired_stock_is_skipped_before_partial_allocation(self):
        result = calculate_fefo_plan([ProductionDemand('P', 'M', 20)], [Batch('OLD', 'M', 100, 'A', date(2026, 9, 18)), Batch('FRESH', 'M', 12, 'B', date(2026, 9, 20))], date(2026, 9, 19))
        self.assertEqual([x['batch'] for x in result['recommendations']], ['FRESH'])
        self.assertEqual(result['shortages'][0]['missing_volume'], '8 кг')

    def test_order_count_changes_actual_demands(self):
        one = self.client.post('/api/plans/calculate', json={**self.payload, 'order_count': 1}).json()
        three = self.client.post('/api/plans/calculate', json=self.payload).json()
        self.assertEqual(one['selected_orders'], 1)
        self.assertEqual(one['summary']['tasks'], 1)
        self.assertEqual(three['summary']['tasks'], 3)
        self.assertNotEqual(one['recommendations'], three['recommendations'])

    def test_line_filters_actual_orders(self):
        for line, count, products in [('line-1', 1, ['Творог 5 %']), ('line-2', 2, ['Кефир 2,5 %', 'Сметана 20 %'])]:
            with self.subTest(line=line):
                response = self.client.post('/api/plans/calculate', json={**self.payload, 'production_line': line, 'order_count': count})
                self.assertEqual(response.status_code, 200)
                self.assertEqual([r['product'] for r in response.json()['recommendations']], products)

    def test_invalid_order_counts_are_rejected(self):
        for count in [-1, 0, 4, 12, 1.5, True]:
            with self.subTest(count=count):
                self.assertEqual(self.client.post('/api/plans/calculate', json={**self.payload, 'order_count': count}).status_code, 422)
        self.assertEqual(self.client.post('/api/plans/calculate', json={**self.payload, 'production_line': 'line-1', 'order_count': 2}).status_code, 422)

    def test_expired_demo_stock_blocks_approval(self):
        response = self.client.post('/api/plans/calculate', json={**self.payload, 'period_start': '2026-09-25', 'period_end': '2026-09-25'})
        self.assertEqual(response.status_code, 200)
        plan = response.json()
        self.assertEqual(plan['recommendations'], [])
        self.assertEqual(plan['summary']['conflicts'], 3)
        self.assertEqual(self.client.post('/api/plans/approve', json={'plan_number': plan['plan_number']}).status_code, 409)
