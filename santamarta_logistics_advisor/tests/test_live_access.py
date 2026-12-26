"""Odoo 19-specific checks for cached diagnoses and native record rules."""
from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'logistics_advisor')
class TestLogisticsLiveAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner = cls.env.ref('base.user_admin')
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.product = cls.env['product.product'].create({'name': 'Live evidence permission fixture', 'is_storable': True})
        cls.peer = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Live evidence peer', 'login': 'logistics_live_evidence_peer',
            'company_id': cls.company.id, 'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set(cls.env.ref('stock.group_stock_user').ids)]})

    def report(self):
        report = self.env['sm.logistics.diagnosis'].with_user(self.owner).create({
            'source_ref': f'product.product,{self.product.id}', 'company_id': self.company.id,
            'warehouse_id': self.warehouse.id, 'analyzer': 'shortage'})
        report.action_diagnose()
        self.assertTrue(report.line_ids)
        return report

    def test_cached_report_and_findings_follow_evidence_revocation(self):
        report = self.report()
        lines = report.line_ids
        self.env['ir.rule'].create({'name': 'Deny cached report product',
            'model_id': self.env['ir.model']._get_id('product.product'),
            'domain_force': f"[('id', '!=', {self.product.id})]",
            'perm_read': True, 'perm_write': False, 'perm_create': False, 'perm_unlink': False})
        for records in [report, lines]:
            with self.assertRaises(AccessError):
                records.read(['id'])
            with self.assertRaises(AccessError):
                records.check_access('write')
            self.assertFalse(records.search([('id', 'in', records.ids)]))
            self.assertEqual(records.search_count([('id', 'in', records.ids)]), 0)
            self.assertFalse(records._read_group([('id', 'in', records.ids)], ['company_id'], ['__count']))

    def test_temporary_reports_and_findings_remain_private_to_creator(self):
        report = self.report()
        self.assertTrue(report.read(['name']))
        for records in [report.with_user(self.peer), report.line_ids.with_user(self.peer)]:
            self.assertFalse(records.search([('id', 'in', records.ids)]))
            with self.assertRaises(AccessError):
                records.read(['id'])
