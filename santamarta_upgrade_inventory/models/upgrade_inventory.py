from datetime import datetime, timezone
from pathlib import Path
import re

from odoo import api, models
from odoo.exceptions import AccessError
from odoo.modules.module import get_module_path
from odoo.release import version


MODULE_STATES = ("installed", "to install", "to upgrade", "to remove")
PRESENT_STATES = ("installed", "to upgrade")
ANALYTIC_PLAN_FIELD = re.compile(r"x_plan[0-9]+_id")


class UpgradeInventory(models.AbstractModel):
    _name = "santamarta.upgrade.inventory"
    _description = "Upgrade preparation inventory"

    @api.model
    @api.readonly
    def get_inventory(self):
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(self.env._("Only Odoo administrators can access the upgrade inventory."))

        reader = self.sudo().with_context(active_test=False, lang="en_US")
        modules, findings, origins = reader._inventory_modules()
        jobs = reader._inventory_jobs()
        for job in jobs:
            if job["active"] and job["failures"]:
                findings.append({
                    "kind": "failing_scheduled_job",
                    "module": (job["xml_id"] or "").partition(".")[0] or None,
                    "detail": job["name"],
                })
        return {
            "schema_version": 2,
            "odoo_version": version,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "modules": [dict(row, review=row["origin"] != "odoo") for row in modules],
            "findings": findings,
            "custom_models": reader._inventory_custom_models(),
            "custom_fields": reader._inventory_custom_fields(),
            "views": reader._classify_active_records(reader._inventory_views(), origins),
            "scheduled_jobs": reader._classify_active_records(jobs, origins),
            "automations": reader._inventory_automations(origins),
        }

    def _record_origin(self, row, origins):
        module = (row["xml_id"] or "").partition(".")[0]
        return origins.get(module, "unknown")

    def _classify_active_records(self, rows, origins):
        classified = []
        for row in rows:
            origin = self._record_origin(row, origins)
            needs_review = origin != "odoo" or row.get("modified") or row.get("failures", 0) > 0
            classified.append(dict(row, origin=origin, review=bool(row["active"] and needs_review)))
        return classified

    def _inventory_modules(self):
        module_model = self.env["ir.module.module"]
        rows = module_model.search([("state", "in", MODULE_STATES)], order="name")
        dependencies = rows.dependencies_id
        dependency_states = {
            row.name: row.state
            for row in module_model.search([("name", "in", list(set(dependencies.mapped("name"))))])
        }
        paths = {
            name: get_module_path(name, display_warning=False)
            for name in set(rows.mapped("name")) | set(dependencies.mapped("name"))
        }
        # Use the directories of Odoo's core addons as a conservative local
        # origin signal. An external directory may also contain Enterprise.
        core_dirs = {Path(paths[name]).resolve().parent for name in ("base", "web") if paths.get(name)}
        origins = {
            name: ("odoo" if Path(path).resolve().parent in core_dirs else "external_addons") if path else "unknown"
            for name, path in paths.items()
        }
        modules = []
        findings = []
        for row in rows:
            depends = [
                {"name": dep.name, "state": dependency_states.get(dep.name, "missing"),
                 "code_available": bool(paths[dep.name])}
                for dep in row.dependencies_id.sorted("name")
            ]
            modules.append({
                "name": row.name,
                "title": row.shortdesc or row.name,
                "author": row.author or None,
                "version": row.latest_version or None,
                "state": row.state,
                "code_available": bool(paths[row.name]),
                "origin": origins[row.name],
                "dependencies": depends,
            })
            if not paths[row.name]:
                findings.append({"kind": "missing_addon", "module": row.name, "detail": row.name})
            if row.state != "installed":
                findings.append({"kind": "pending_module_change", "module": row.name, "detail": row.state})
            if row.state in PRESENT_STATES:
                for dep in depends:
                    if dep["state"] not in PRESENT_STATES or not dep["code_available"]:
                        findings.append({"kind": "unavailable_dependency", "module": row.name, "detail": dep["name"]})
        return modules, findings, origins

    def _inventory_custom_models(self):
        rows = self.env["ir.model"].search([("state", "=", "manual")], order="model")
        xml_ids = rows.get_external_id()
        return [
            {"model": row.model, "name": row.name, "xml_id": xml_ids.get(row.id) or None,
             "origin": "database", "review": True}
            for row in rows
        ]

    def _inventory_custom_fields(self):
        rows = self.env["ir.model.fields"].search([("state", "=", "manual")], order="model, name")
        xml_ids = rows.get_external_id()
        # Analytic plans can generate columns at runtime without external IDs.
        dynamic_plan_columns = set()
        analytic_models = set()
        if "account.analytic.plan" in self.env:
            project_plan_id = self.env["ir.config_parameter"].get_param("analytic.project_plan")
            root_plans = self.env["account.analytic.plan"].search([("parent_id", "=", False)])
            dynamic_plan_columns = {f"x_plan{plan.id}_id" for plan in root_plans if str(plan.id) != project_plan_id}
            analytic_models = self.env.registry.descendants(["analytic.plan.fields.mixin"], "_inherit")

        fields = []
        for row in rows:
            xml_id = xml_ids.get(row.id) or None
            generated_plan = (
                bool(ANALYTIC_PLAN_FIELD.fullmatch(row.name))
                and xml_id in {
                    f"{module}.field_{row.model.replace('.', '_')}__{row.name}"
                    for module in ("analytic", "project")
                }
            )
            if not xml_id or xml_id.startswith("__export__."):
                generated_plan = (
                    row.name in dynamic_plan_columns
                    and row.model in analytic_models
                    and row.ttype == "many2one"
                    and row.relation == "account.analytic.account"
                    and row.store
                    and not row.related
                    and row.on_delete == "restrict"
                    and row.copied
                    and bool(row.index)
                )
            fields.append({
                "model": row.model, "name": row.name, "type": row.ttype,
                "relation": row.relation or None, "required": row.required,
                "stored": row.store, "xml_id": xml_id,
                "origin": "odoo_generated" if generated_plan else "database",
                "review": not generated_plan,
            })
        return fields

    def _inventory_views(self):
        rows = self.env["ir.ui.view"].search(
            ["|", ("inherit_id", "!=", False), ("arch_updated", "=", True)], order="model, name, id"
        )
        xml_ids = (rows | rows.inherit_id).get_external_id()
        return [
            {
                "name": row.name, "model": row.model or None, "type": row.type,
                "active": row.active, "modified": row.arch_updated, "xml_id": xml_ids.get(row.id) or None,
                "parent_name": row.inherit_id.name or None,
                "parent_xml_id": xml_ids.get(row.inherit_id.id) or None,
            }
            for row in rows
        ]

    def _inventory_jobs(self):
        rows = self.env["ir.cron"].search([], order="cron_name, id")
        xml_ids = rows.get_external_id()
        return [
            {
                "name": row.cron_name, "model": row.model_id.model,
                "active": row.active, "interval": row.interval_number,
                "interval_type": row.interval_type, "failures": row.failure_count,
                "xml_id": xml_ids.get(row.id) or None,
            }
            for row in rows
        ]

    def _inventory_automations(self, origins):
        if "base.automation" not in self.env:
            return {"available": False, "items": []}
        rows = self.env["base.automation"].search([], order="name, id")
        xml_ids = rows.get_external_id()
        items = [
            {
                "name": row.name, "model": row.model_id.model,
                "active": row.active, "trigger": row.trigger,
                "xml_id": xml_ids.get(row.id) or None,
            }
            for row in rows
        ]
        return {"available": True, "items": self._classify_active_records(items, origins)}
