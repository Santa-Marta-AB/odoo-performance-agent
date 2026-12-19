from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase

from ..models import request_metrics


class TestRequestMetrics(TransactionCase):
    def test_scheduled_capture_is_local_and_restricted(self):
        history = self.env['santamarta.performance.snapshot']
        before = history.search_count([])
        cron = self.env.ref('santamarta_performance_agent.ir_cron_collect_snapshot')
        self.assertEqual(cron.code, 'model.capture_local_snapshot()')
        self.env[cron.model_id.model].capture_local_snapshot()
        self.assertEqual(history.search_count([]), before + 1)
        self.assertIn('cpu_percent', history.search([], limit=1).metrics)
        with self.assertRaises(AccessError):
            history.with_user(self.env.ref('base.public_user')).search([])

    def test_collector_aggregates_sampled_percentiles(self):
        self.env.cr.execute("INSERT INTO santamarta_request_sample(duration_ms,category) VALUES (10,'sales'),(20,'sales'),(2100,'sales')")
        metrics = self.env['santamarta.performance.agent.collector'].collect_snapshot()['metrics']
        sales = metrics['response_by_app']['sales']
        self.assertGreaterEqual(sales['count'], 3)
        self.assertGreaterEqual(sales['slow_count'], 1)
        self.assertGreaterEqual(sales['p99_ms'], sales['p95_ms'])

    def test_category_uses_only_fixed_aggregate_labels(self):
        category = request_metrics.request_category
        self.assertEqual(category('/web/dataset/call_kw', 'sale.order'), 'sales')
        self.assertEqual(category('/web/dataset/call_button', 'stock.move'), 'inventory')
        self.assertEqual(category('/web/dataset/call_kw', 'account.move'), 'accounting')
        self.assertEqual(category('/web/dataset/call_kw', 'res.partner'), 'contacts')
        self.assertEqual(category('/private/secret', 'sale.order'), 'other')
        self.assertEqual(category('/web/dataset/call_kw', 'private.customer.name'), 'other')

    def test_summary_excludes_old_samples_and_computes_p95(self):
        with request_metrics._lock:
            previous = list(request_metrics._samples)
            request_metrics._samples.clear()
            request_metrics._samples.extend([(100.0, float(i)) for i in range(1, 21)])
            request_metrics._samples.append((-201.0, 10000.0))
        try:
            with patch.object(request_metrics.time, 'monotonic', return_value=100.0):
                result = request_metrics.response_summary()
            self.assertEqual(result['response_count_5m'], 20)
            self.assertEqual(result['response_p95_ms'], 19.0)
        finally:
            with request_metrics._lock:
                request_metrics._samples.clear()
                request_metrics._samples.extend(previous)
