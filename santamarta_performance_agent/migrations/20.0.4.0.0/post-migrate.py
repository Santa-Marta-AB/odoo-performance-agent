from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    module = "santamarta_performance_agent"
    env.ref(f"{module}.ir_cron_collect_snapshot").code = "model.capture_local_snapshot()"
    obsolete = ["cloud_enabled", "cloud_url", "cloud_token", "instance_id", "environment"]
    env["ir.config_parameter"].search([("key", "in", [f"{module}.{key}" for key in obsolete])]).unlink()
