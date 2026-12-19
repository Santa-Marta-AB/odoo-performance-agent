import json
import os
import shutil
import time
from datetime import datetime, timedelta, timezone

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.release import version as odoo_version

class PerformanceSnapshot(models.Model):
    _name = 'santamarta.performance.snapshot'
    _description = 'Local Odoo performance snapshot'
    _order = 'collected_at desc, id desc'

    collected_at = fields.Datetime(required=True, index=True)
    metrics = fields.Json(required=True)


def host_cpu_counters():
    with open('/proc/sys/kernel/random/boot_id', encoding='utf-8') as stream:
        boot_id = stream.read().strip()
    with open('/proc/stat', encoding='utf-8') as stream:
        fields = stream.readline().split()
    if not boot_id or len(fields) < 9 or fields[0] != 'cpu':
        raise ValueError('CPU counters unavailable')
    user, nice, system, idle, wait, irq, softirq, steal = map(int, fields[1:9])
    total = user + nice + system + idle + wait + irq + softirq + steal
    return boot_id, time.monotonic(), total, idle + wait


def cpu_percent(params):
    """Measure host CPU utilization between collections on the same boot."""
    try:
        boot, timestamp, total, idle = host_cpu_counters()
    except (OSError, ValueError):
        return None

    key = 'santamarta_performance_agent.cpu_baseline'
    previous = params.get_param(key)
    params.set_param(key, json.dumps([boot, timestamp, total, idle]))
    if not previous:
        return None
    try:
        last_boot, last_timestamp, last_total, last_idle = json.loads(previous)
        if last_boot != boot or not 0 < timestamp - last_timestamp <= 900:
            return None
        delta, idle_delta = total - last_total, idle - last_idle
        if delta > 0 and 0 <= idle_delta <= delta:
            return round(100 * (delta - idle_delta) / delta, 2)
    except (TypeError, ValueError):
        pass
    return None


def odoo_process_metrics():
    """Count visible Odoo processes and their resident memory on Linux."""
    try:
        entries = os.listdir('/proc')
    except OSError:
        return None, None
    count = resident = 0
    page_size = os.sysconf('SC_PAGE_SIZE')
    for pid in entries:
        if not pid.isdigit():
            continue
        try:
            with open('/proc/%s/cmdline' % pid, 'rb') as stream:
                arguments = stream.read().split(b'\0')
            if not any(arg.endswith(b'/odoo-bin') or arg == b'odoo-bin' for arg in arguments):
                continue
            with open('/proc/%s/statm' % pid, encoding='ascii') as stream:
                rss = int(stream.read().split()[1]) * page_size
            count += 1
            resident += rss
        except (OSError, ValueError, IndexError):
            continue
    return count, resident


class PerformanceAgentCollector(models.AbstractModel):
    _name = "santamarta.performance.agent.collector"
    _description = "Santa Marta Performance Agent Collector"

    @api.model
    def collect_snapshot(self):
        if not (self.env.su or self.env.user.has_group("base.group_system")):
            raise AccessError(self.env._("Only administrators can collect performance metrics."))
        params = self.env["ir.config_parameter"].sudo()
        meminfo = {}
        try:
            with open("/proc/meminfo", encoding="utf-8") as stream:
                for line in stream:
                    key, value = line.split(":", 1)
                    meminfo[key] = int(value.strip().split()[0])
        except (OSError, ValueError):
            pass
        total, available = meminfo.get("MemTotal"), meminfo.get("MemAvailable")
        memory_percent = round((1 - available / total) * 100, 2) if total and available is not None else None
        disk = shutil.disk_usage(os.getcwd())
        self.env.cr.execute("""SELECT pg_database_size(current_database()), count(*),
            count(*) FILTER (WHERE state = 'active'),
            count(*) FILTER (WHERE wait_event_type = 'Lock'),
            count(*) FILTER (WHERE state = 'idle in transaction'),
            count(*) FILTER (WHERE usename IS DISTINCT FROM current_user),
            pg_has_role(current_user, 'pg_read_all_stats', 'MEMBER')
            FROM pg_stat_activity WHERE datname = current_database()""")
        db_size, db_connections, db_active, db_lock_waits, db_idle_transactions, other_users, can_read_all = self.env.cr.fetchone()
        if other_users and not can_read_all:
            db_active = db_lock_waits = db_idle_transactions = None
        installed_modules = self.env['ir.module.module'].sudo().search_count([('state', '=', 'installed')])
        pending_modules = self.env['ir.module.module'].sudo().search_count([('state', 'in', ['to upgrade', 'to install', 'to remove'])])
        process_count, process_rss = odoo_process_metrics()
        cron = self.env['ir.cron'].sudo()
        cron_failed = cron.search_count([('active', '=', True), ('failure_count', '>', 0)])
        cron_overdue = cron.search_count([('active', '=', True), ('nextcall', '<', datetime.utcnow())])
        # Odoo 19 refreshes its device activity timestamps about once per hour.
        self.env.cr.execute("""
            SELECT count(DISTINCT user_id), count(DISTINCT session_identifier)
            FROM res_device_log
            WHERE revoked IS NOT TRUE AND user_id IS NOT NULL
              AND last_activity >= (now() AT TIME ZONE 'UTC') - interval '1 hour'
        """)
        observed_users, observed_sessions = self.env.cr.fetchone()
        mail_queued = self.env['mail.mail'].sudo().search_count([('state', '=', 'outgoing')]) if 'mail.mail' in self.env.registry.models else None
        metrics = {"odoo_version": odoo_version, "cpu_percent": cpu_percent(params), "memory_percent": memory_percent, "disk_percent": round(disk.used / disk.total * 100, 2), "db_size_bytes": db_size, "db_connections": db_connections, "db_active": db_active, "db_lock_waits": db_lock_waits, "db_idle_transactions": db_idle_transactions, "mail_queued": mail_queued, "installed_modules": installed_modules, "pending_modules": pending_modules, "odoo_processes": process_count, "odoo_rss_bytes": process_rss, "cron_failed": cron_failed, "cron_overdue": cron_overdue, "observed_users_1h": observed_users, "observed_sessions_1h": observed_sessions, "load_1m": os.getloadavg()[0] if hasattr(os, "getloadavg") else None, "cpu_cores": os.cpu_count()}
        self.env.cr.execute("SELECT to_regclass('santamarta_request_sample')")
        if self.env.cr.fetchone()[0]:
            self.env.cr.execute("SELECT count(*), count(*) FILTER (WHERE duration_ms >= 2000), percentile_cont(ARRAY[0.5,0.95,0.99]) WITHIN GROUP (ORDER BY duration_ms) FROM santamarta_request_sample WHERE recorded_at >= (now() AT TIME ZONE 'UTC') - interval '5 minutes'")
            count, slow, percentiles = self.env.cr.fetchone()
            metrics.update(response_count_5m=count, response_slow_count_5m=slow,
                response_p50_ms=round(percentiles[0], 2) if percentiles else None,
                response_p95_ms=round(percentiles[1], 2) if percentiles else None,
                response_p99_ms=round(percentiles[2], 2) if percentiles else None)
            self.env.cr.execute("SELECT category, count(*), count(*) FILTER (WHERE duration_ms >= 2000), percentile_cont(ARRAY[0.5,0.95,0.99]) WITHIN GROUP (ORDER BY duration_ms) FROM santamarta_request_sample WHERE recorded_at >= (now() AT TIME ZONE 'UTC') - interval '5 minutes' GROUP BY category")
            metrics['response_by_app'] = {category: {'count': sample_count, 'slow_count': slow_count, 'p50_ms': round(values[0], 2), 'p95_ms': round(values[1], 2), 'p99_ms': round(values[2], 2)} for category, sample_count, slow_count, values in self.env.cr.fetchall()}
            self.env.cr.execute("DELETE FROM santamarta_request_sample WHERE recorded_at < (now() AT TIME ZONE 'UTC') - interval '24 hours'")
        else:
            metrics.update(response_count_5m=None, response_p95_ms=None)
        return {"collected_at": datetime.now(timezone.utc).isoformat(), "metrics": metrics}

    @api.model
    def capture_local_snapshot(self):
        snapshot = self.collect_snapshot()
        history = self.env["santamarta.performance.snapshot"].sudo()
        collected_at = datetime.fromisoformat(snapshot["collected_at"]).replace(tzinfo=None)
        history.create({"collected_at": collected_at, "metrics": snapshot["metrics"]})
        history.search([("collected_at", "<", collected_at - timedelta(days=7))]).unlink()
