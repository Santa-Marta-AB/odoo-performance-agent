from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


class TestUpgradeInventory(TransactionCase):
    def test_inventory_contains_current_addon_metadata(self):
        report = self.env["santamarta.upgrade.inventory"].get_inventory()
        self.assertEqual(report["schema_version"], 2)
        addon = next(row for row in report["modules"] if row["name"] == "santamarta_upgrade_inventory")
        self.assertEqual(addon["state"], "installed")
        self.assertTrue(addon["code_available"])
        self.assertTrue(addon["review"])
        self.assertIn("web", [dep["name"] for dep in addon["dependencies"]])
        self.assertEqual(report["automations"]["available"], "base.automation" in self.env)
        standard_job = next(
            row for row in report["scheduled_jobs"] if row["xml_id"] == "base.autovacuum_job"
        )
        self.assertEqual(standard_job["origin"], "odoo")
        self.assertFalse(standard_job["review"])

    def test_inventory_requires_an_administrator(self):
        inventory = self.env["santamarta.upgrade.inventory"].with_user(self.env.ref("base.public_user"))
        with self.assertRaises(AccessError):
            inventory.get_inventory()


@tagged("-at_install", "post_install")
class TestUpgradeInventoryAnalytic(TransactionCase):
    def test_runtime_analytic_field_does_not_require_migration_review(self):
        if "account.analytic.plan" not in self.env:
            self.skipTest("Analytic is not installed")
        self.addCleanup(self.registry.reset_changes)
        plan = self.env["account.analytic.plan"].create({"name": "Upgrade Inventory test plan"})
        field_name = plan._strict_column_name()
        self.env["ir.model.fields"].with_context(update_custom_fields=True).create({
            "name": field_name,
            "field_description": "Custom partner field",
            "model_id": self.env["ir.model"]._get_id("res.partner"),
            "ttype": "many2one",
            "relation": "account.analytic.account",
            "on_delete": "restrict",
            "copied": True,
            "index": self.env["ir.model.fields"].search([
                ("model", "=", "account.analytic.line"), ("name", "=", field_name)
            ], limit=1).index,
        })
        report = self.env["santamarta.upgrade.inventory"].get_inventory()
        fields = {row["model"]: row for row in report["custom_fields"] if row["name"] == field_name}

        generated = fields["account.analytic.line"]
        self.assertIsNone(generated["xml_id"])
        self.assertEqual(generated["origin"], "odoo_generated")
        self.assertFalse(generated["review"])
        self.assertEqual(fields["res.partner"]["origin"], "database")
        self.assertTrue(fields["res.partner"]["review"])
