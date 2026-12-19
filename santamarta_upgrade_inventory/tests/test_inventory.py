from odoo.exceptions import AccessError
from odoo.tests import TransactionCase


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
