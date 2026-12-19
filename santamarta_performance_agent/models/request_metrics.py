"""Bounded, process-local timing samples; no paths or user details are stored."""
import threading
import time
import random
from collections import deque

from odoo import models
from odoo.http import request

_samples = deque(maxlen=4096)
_lock = threading.Lock()
_window_seconds = 300


def request_category(path, model):
    """Return a fixed category; never retain the URL, model, method or arguments."""
    if not isinstance(model, str) or not path.startswith(('/web/dataset/call_kw', '/web/dataset/call_button')):
        return 'other'
    for prefix, category in (('sale.', 'sales'), ('stock.', 'inventory'), ('account.', 'accounting'), ('res.partner', 'contacts')):
        if model == prefix or (prefix.endswith('.') and model.startswith(prefix)):
            return category
    return 'other'


def response_summary():
    cutoff = time.monotonic() - _window_seconds
    with _lock:
        values = sorted(duration for timestamp, duration in _samples if timestamp >= cutoff)
    if not values:
        return {"response_count_5m": 0, "response_p95_ms": None}
    index = max(0, (95 * len(values) + 99) // 100 - 1)
    return {"response_count_5m": len(values), "response_p95_ms": round(values[index], 2)}


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _dispatch(cls, endpoint):
        started = time.monotonic()
        try:
            return super()._dispatch(endpoint)
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000
            with _lock:
                _samples.append((time.monotonic(), elapsed_ms))
            # A small sampled write provides cross-worker aggregation without storing URLs or users.
            # It participates in the request transaction; failed/rolled-back requests are not counted.
            if random.random() < 0.01 and request and request.env:
                try:
                    category = request_category(request.httprequest.path, request.params.get('model'))
                    with request.env.cr.savepoint(flush=False):
                        request.env.cr.execute('INSERT INTO santamarta_request_sample (duration_ms, category) VALUES (%s, %s)', [elapsed_ms, category])
                except Exception:
                    # Monitoring must not prevent a request from completing.
                    pass


class RequestSample(models.Model):
    _name = 'santamarta.request.sample'
    _description = 'Anonymous sampled request duration'
    _auto = False
    _log_access = False

    def init(self):
        self.env.cr.execute('''CREATE TABLE IF NOT EXISTS santamarta_request_sample (
            id BIGSERIAL PRIMARY KEY,
            recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
            duration_ms DOUBLE PRECISION NOT NULL CHECK (duration_ms >= 0)
        )''')
        self.env.cr.execute("ALTER TABLE santamarta_request_sample ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT 'other'")
        self.env.cr.execute('CREATE INDEX IF NOT EXISTS santamarta_request_sample_time_idx ON santamarta_request_sample(recorded_at)')
