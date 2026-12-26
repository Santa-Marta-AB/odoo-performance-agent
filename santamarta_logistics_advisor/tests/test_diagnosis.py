from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'logistics_advisor')
class TestLogisticsDiagnosis(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.wh = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.wh2 = cls.env['stock.warehouse'].create({'name': 'Advisor second warehouse', 'code': 'LA2', 'company_id': cls.company.id})
        cls.product = cls.env['product.product'].create({'name': 'Advisor test component', 'is_storable': True})
        cls.customer = cls.env.ref('stock.stock_location_customers')
        cls.supplier = cls.env.ref('stock.stock_location_suppliers')
        cls.partner = cls.env['res.partner'].create({'name': 'Advisor test customer'})
        cls.due = fields.Datetime.now() + timedelta(days=3)
        cls.engine = cls.env['sm.logistics.engine']

    def move(self, product=None, qty=4, incoming=False, date=False, warehouse=None, **extra):
        wh = warehouse or self.wh
        values = {'company_id': self.company.id,
            'product_id': (product or self.product).id, 'product_uom_qty': qty,
            'product_uom': (product or self.product).uom_id.id,
            'location_id': self.supplier.id if incoming else wh.lot_stock_id.id,
            'location_dest_id': wh.lot_stock_id.id if incoming else self.customer.id,
            'picking_type_id': wh.in_type_id.id if incoming else wh.out_type_id.id,
            'date': date or self.due, 'date_deadline': self.due, 'state': 'confirmed'}
        return self.env['stock.move'].create(dict(values, **extra))

    def diagnose(self, source=None, analyzer='shortage', **kwargs):
        return self.engine.diagnose(source or self.product, self.company, self.wh, [analyzer], deadline=self.due, **kwargs)

    def bom(self, product, lines):
        return self.env['mrp.bom'].create({'product_tmpl_id': product.product_tmpl_id.id,
            'product_id': product.id, 'company_id': self.company.id, 'product_qty': 1,
            'bom_line_ids': [Command.create({'product_id': p.id, 'product_qty': q, 'product_uom_id': p.uom_id.id}) for p, q in lines]})

    def test_uncovered_without_supply(self):
        result = self.diagnose(quantity=4)
        self.assertEqual(result[0]['code'], 'uncovered')
        self.assertEqual(result[0]['quantity'], 4)

    def test_pending_supply_on_time(self):
        self.move(qty=4, incoming=True, date=self.due - timedelta(days=1))
        result = self.diagnose(quantity=4)
        self.assertEqual(result[0]['code'], 'pending_supply')
        self.assertEqual(result[0]['severity'], 'info')

    def test_pending_supply_late(self):
        self.move(qty=4, incoming=True, date=self.due + timedelta(days=1))
        result = self.diagnose(quantity=4)
        self.assertEqual(result[0]['code'], 'late_supply')
        self.assertEqual(result[0]['quantity'], 4)

    def test_shared_supply_not_double_counted(self):
        first = self.move(qty=4)
        second = self.move(qty=4)
        self.move(qty=4, incoming=True, date=self.due - timedelta(days=1))
        first_result = self.diagnose(first)
        second_result = self.diagnose(second)
        self.assertEqual(first_result[0]['code'], 'pending_supply')
        self.assertEqual(second_result[0]['code'], 'uncovered')
        self.assertEqual(second_result[0]['quantity'], 4)

    def test_linked_supply_is_not_given_to_another_order(self):
        first = self.move(qty=4)
        second = self.move(qty=4)
        self.move(qty=4, incoming=True, date=self.due - timedelta(days=1), move_dest_ids=[Command.link(second.id)])
        self.assertEqual(self.diagnose(first)[0]['code'], 'uncovered')
        self.assertEqual(self.diagnose(second)[0]['code'], 'pending_supply')

    def test_reserved_inventory_is_unavailable_to_other_order(self):
        self.env['stock.quant']._update_available_quantity(self.product, self.wh.lot_stock_id, 4)
        first = self.move(qty=4)
        first._action_assign()
        second = self.move(qty=4)
        self.assertEqual(self.diagnose(first)[0]['code'], 'covered')
        self.assertEqual(self.diagnose(second)[0]['code'], 'uncovered')
        result = self.diagnose(second, 'reservation')
        self.assertEqual(result[0]['code'], 'incomplete')
        self.assertIn('reserved by all operations 4.000', result[0]['evidence'])

    def test_manual_reservation_is_normal(self):
        self.wh.out_type_id.reservation_method = 'manual'
        self.assertEqual(self.diagnose(self.move(), 'reservation')[0]['code'], 'manual')
        self.assertEqual(self.diagnose(self.move(), 'reservation')[0]['severity'], 'info')

    def test_future_reservation_is_normal(self):
        self.wh.out_type_id.write({'reservation_method': 'by_date', 'reservation_days_before': 0})
        self.assertEqual(self.diagnose(self.move(), 'reservation')[0]['code'], 'not_due')

    def test_missing_route(self):
        isolated = self.env['stock.location'].create({'name': 'Advisor isolated', 'usage': 'internal', 'company_id': self.company.id})
        results = self.engine._procurement_chain(self.product, isolated, self.wh, 1, self.due,
            self.product, self.env['stock.route'], 100)
        self.assertEqual(results[0]['code'], 'no_pull_rule')

    def test_missing_supplier_and_native_fallback(self):
        rule = self.env['stock.rule'].search([('action', '=', 'buy'), ('company_id', '=', self.company.id)], limit=1)
        self.assertTrue(rule)
        self.assertEqual(self.engine._supplier_findings(self.product, rule, 1, self.due)[0]['code'], 'missing_supplier')
        self.env['product.supplierinfo'].create({'product_tmpl_id': self.product.product_tmpl_id.id,
            'partner_id': self.partner.id, 'min_qty': 100, 'price': 10})
        self.assertEqual(self.engine._supplier_findings(self.product, rule, 1, self.due)[0]['code'], 'supplier_fallback')
        self.assertEqual(self.engine._supplier_findings(self.product, rule, 100, self.due)[0]['code'], 'valid_supplier')

    def test_missing_manufacturing_bom(self):
        route = self.env['stock.route'].create({'name': 'Advisor manufacturing test'})
        self.env['stock.rule'].create({'name': 'Advisor manufacture', 'route_id': route.id,
            'action': 'manufacture', 'location_dest_id': self.wh.lot_stock_id.id,
            'picking_type_id': self.wh.manu_type_id.id, 'company_id': self.company.id})
        self.product.route_ids = [Command.set(route.ids)]
        self.assertIn('missing_bom', [f['code'] for f in self.diagnose(analyzer='procurement')])

    def test_mts_policy_and_manual_orderpoint(self):
        route = self.env['stock.route'].create({'name': 'Advisor MTS'})
        self.env['stock.rule'].create({'name': 'Advisor pull', 'route_id': route.id, 'action': 'pull',
            'procure_method': 'make_to_stock', 'location_src_id': self.wh.lot_stock_id.id,
            'location_dest_id': self.customer.id, 'picking_type_id': self.wh.out_type_id.id,
            'company_id': self.company.id})
        self.env['stock.warehouse.orderpoint'].create({'product_id': self.product.id,
            'warehouse_id': self.wh.id, 'location_id': self.wh.lot_stock_id.id,
            'company_id': self.company.id, 'trigger': 'manual', 'product_min_qty': 0, 'product_max_qty': 4})
        move = self.move(route_ids=[Command.set(route.ids)])
        result = self.diagnose(move, 'procurement')
        policy = next(f for f in result if f['code'] == 'mts_policy')
        self.assertEqual(policy['severity'], 'info')
        self.assertIn('1 manual', policy['observed'])
        self.env['stock.warehouse.orderpoint'].search([('product_id', '=', self.product.id)]).trigger = 'auto'
        updated = self.diagnose(move, 'procurement')
        self.assertIn('1 automatic', next(f for f in updated if f['code'] == 'mts_policy')['observed'])

    def test_multilevel_bom_shared_components(self):
        a, b, root = self.env['product.product'].create([
            {'name': name, 'is_storable': True} for name in ['Assembly A', 'Assembly B', 'Finished']])
        self.bom(a, [(self.product, 2)])
        self.bom(b, [(self.product, 3)])
        self.bom(root, [(a, 1), (b, 1)])
        result = self.diagnose(root)
        components = [f for f in result if f['product_id'] == self.product.id]
        self.assertEqual(len(components), 1)
        self.assertEqual(components[0]['quantity'], 5)

    def test_shared_components_at_different_depths(self):
        assembly, root = self.env['product.product'].create([
            {'name': name, 'is_storable': True} for name in ['Assembly', 'Finished mixed']])
        self.bom(assembly, [(self.product, 3)])
        self.bom(root, [(self.product, 3), (assembly, 1)])
        self.env['stock.quant']._update_available_quantity(self.product, self.wh.lot_stock_id, 4)
        result = self.diagnose(root)
        shortage = sum(f['quantity'] for f in result if f['product_id'] == self.product.id)
        self.assertEqual(shortage, 2)

    def test_other_warehouse_inventory_not_used(self):
        self.env['stock.quant']._update_available_quantity(self.product, self.wh2.lot_stock_id, 20)
        self.assertEqual(self.diagnose(quantity=4)[0]['quantity'], 4)

    def test_draft_documents_have_no_invented_flow(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        result = self.diagnose(order, 'flow')
        self.assertEqual(result[0]['code'], 'no_explicit_flow')
        self.assertEqual(result[0]['confidence'], 'undetermined')

    def test_shared_document_flow_is_explicit(self):
        first = self.move()
        second = self.move()
        self.move(incoming=True, move_dest_ids=[Command.set((first | second).ids)])
        result = self.diagnose(first, 'flow')
        self.assertTrue(any(f['source_ref'] == 'stock.move,%s' % second.id for f in result))
        self.assertTrue(all(f['confidence'] == 'confirmed' for f in result))

    def test_no_committed_date_is_indeterminate(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        result = self.engine.diagnose(order, self.company, self.wh, ['risk'])
        self.assertEqual(result[0]['code'], 'no_commitment')

    def test_document_access_and_company_separation(self):
        company_b = self.env['res.company'].create({'name': 'Advisor restricted company'})
        wh_b = self.env['stock.warehouse'].search([('company_id', '=', company_b.id)], limit=1)
        if not wh_b:
            wh_b = self.env['stock.warehouse'].create({'name': 'Restricted WH', 'code': 'LAR', 'company_id': company_b.id})
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Advisor restricted operator', 'login': 'advisor_restricted',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'group_ids': [Command.set(self.env.ref('stock.group_stock_user').ids)]})
        engine = self.engine.with_user(user).with_context(allowed_company_ids=[self.company.id])
        with self.assertRaises(AccessError):
            engine.diagnose(self.product, company_b, wh_b, ['shortage'])
        with self.assertRaises(UserError):
            self.engine.diagnose(self.product, self.company, wh_b, ['shortage'])
        hidden_order = self.env['sale.order'].with_company(company_b).create({'partner_id': self.partner.id, 'company_id': company_b.id, 'warehouse_id': wh_b.id})
        with self.assertRaises(AccessError):
            engine.diagnose(hidden_order, self.company, self.wh, ['shortage'])

    def test_diagnosis_never_writes_logistics(self):
        move = self.move()
        self.env.flush_all()
        models = ['stock.move', 'stock.quant', 'stock.rule', 'stock.warehouse.orderpoint',
                  'purchase.order', 'sale.order', 'mrp.production', 'mrp.bom']
        def forbidden(*args, **kwargs):
            raise AssertionError('The diagnosis attempted to mutate a logistics record')
        from contextlib import ExitStack
        with ExitStack() as stack:
            for model in models:
                for method in ('write', 'create', 'unlink'):
                    stack.enter_context(patch.object(type(self.env[model]), method, forbidden))
            self.engine.diagnose(move, self.company, self.wh)

    def test_budget_failure_is_explicit(self):
        for number in range(3):
            self.move(qty=number + 1)
        with self.assertRaises(UserError):
            self.engine._coverage(self.product, self.wh.lot_stock_id, 4, self.due, 1)

    def test_native_uom_conversion(self):
        pack = self.env['uom.uom'].create({'name': 'Advisor pack of six',
            'relative_uom_id': self.product.uom_id.id, 'relative_factor': 6})
        move = self.move(qty=2, product_uom=pack.id)
        self.assertEqual(self.diagnose(move)[0]['quantity'], 12)

    def test_bom_unit_conversion(self):
        root = self.env['product.product'].create({'name': 'BOM unit test', 'is_storable': True})
        pack = self.env['uom.uom'].create({'name': 'Component box of six',
            'relative_uom_id': self.product.uom_id.id, 'relative_factor': 6})
        bom = self.bom(root, [(self.product, 2)])
        bom.bom_line_ids.product_uom_id = pack
        result = self.diagnose(root)
        child = next(f for f in result if f['product_id'] == self.product.id)
        self.assertEqual(child['quantity'], 12)

    def test_stock_covered_has_no_false_positive(self):
        self.env['stock.quant']._update_available_quantity(self.product, self.wh.lot_stock_id, 10)
        result = self.diagnose(quantity=4)
        self.assertEqual(result[0]['code'], 'covered')
        self.assertEqual(result[0]['severity'], 'info')
        self.assertEqual(result[0]['quantity'], 0)

    def test_tracking_lot_stock(self):
        self.product.tracking = 'lot'
        lot = self.env['stock.lot'].create({'name': 'Advisor lot', 'product_id': self.product.id, 'company_id': self.company.id})
        self.env['stock.quant']._update_available_quantity(self.product, self.wh.lot_stock_id, 4, lot_id=lot)
        self.assertEqual(self.diagnose(quantity=4)[0]['code'], 'covered')

    def test_owner_constraint_excludes_other_stock(self):
        owner = self.env['res.partner'].create({'name': 'Consignment owner'})
        self.env['stock.quant']._update_available_quantity(self.product, self.wh.lot_stock_id, 4, owner_id=owner)
        constrained = self.move(restrict_partner_id=self.partner.id)
        self.assertEqual(self.diagnose(constrained)[0]['code'], 'uncovered')

    def test_expired_time_budget_is_failure(self):
        with self.assertRaises(UserError):
            self.engine.with_context(advisor_deadline=0).diagnose(self.product, self.company, self.wh, ['shortage'])

    def test_variant_specific_bom_selection(self):
        attribute = self.env['product.attribute'].create({'name': 'Advisor size'})
        values = self.env['product.attribute.value'].create([
            {'name': name, 'attribute_id': attribute.id} for name in ['Small', 'Large']])
        template = self.env['product.template'].create({'name': 'Advisor variant assembly', 'is_storable': True,
            'attribute_line_ids': [Command.create({'attribute_id': attribute.id, 'value_ids': [Command.set(values.ids)]})]})
        variants = template.product_variant_ids.sorted('id')
        self.bom(variants[0], [(self.product, 2)])
        self.bom(variants[1], [(self.product, 7)])
        first = self.diagnose(variants[0])
        second = self.diagnose(variants[1])
        self.assertEqual(next(f for f in first if f['product_id'] == self.product.id)['quantity'], 2)
        self.assertEqual(next(f for f in second if f['product_id'] == self.product.id)['quantity'], 7)

    def test_finished_move_only_keeps_document_flow(self):
        move = self.move(state='done')
        self.assertEqual(self.diagnose(move, 'procurement'), [])
        self.assertEqual(self.diagnose(move, 'shortage'), [])

    def test_delivery_on_time_pending_supply_has_no_false_risk(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id,
            'warehouse_id': self.wh.id, 'commitment_date': self.due,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 4})]})
        demand = self.move(sale_line_id=order.order_line.id)
        self.move(qty=4, incoming=True, date=self.due - timedelta(days=1), move_dest_ids=[Command.link(demand.id)])
        result = self.engine.diagnose(order, self.company, self.wh, ['risk'])
        self.assertTrue(all(f['severity'] == 'info' for f in result))

    def test_delivery_late_receipt_is_risk(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id,
            'warehouse_id': self.wh.id, 'commitment_date': self.due,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 4})]})
        demand = self.move(sale_line_id=order.order_line.id)
        self.move(qty=4, incoming=True, date=self.due + timedelta(days=1), move_dest_ids=[Command.link(demand.id)])
        result = self.engine.diagnose(order, self.company, self.wh, ['risk'])
        self.assertTrue(any(f['code'] == 'delivery_late_supply' for f in result))

    def test_caller_recordset_does_not_elevate_permissions(self):
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Advisor denied document', 'login': 'advisor_denied_document',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'group_ids': [Command.set(self.env.ref('stock.group_stock_user').ids)]})
        self.env['ir.rule'].create({'name': 'Deny sales document for synthetic test',
            'model_id': self.env['ir.model']._get_id('sale.order'), 'perm_read': True, 'perm_write': False, 'perm_create': False, 'perm_unlink': False,
            'domain_force': "[('id', '=', 0)]"})
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        with self.assertRaises(AccessError):
            self.engine.with_user(user).diagnose(order.sudo(), self.company, self.wh, ['shortage'])

    def test_many_competing_demands_share_one_bounded_ledger(self):
        picking = self.env['stock.picking'].create({'picking_type_id': self.wh.out_type_id.id,
            'location_id': self.wh.lot_stock_id.id, 'location_dest_id': self.customer.id})
        values = {'company_id': self.company.id, 'product_id': self.product.id,
            'product_uom_qty': 1, 'product_uom': self.product.uom_id.id,
            'location_id': self.wh.lot_stock_id.id, 'location_dest_id': self.customer.id,
            'picking_id': picking.id, 'picking_type_id': self.wh.out_type_id.id,
            'state': 'confirmed', 'date': self.due, 'date_deadline': self.due}
        self.env['stock.move'].create([dict(values) for number in range(100)])
        self.move(qty=50, incoming=True, date=self.due - timedelta(days=1))
        self.env.flush_all()
        before = self.env.cr.sql_log_count
        result = self.diagnose(picking)
        queries = self.env.cr.sql_log_count - before
        self.assertEqual(len(result), 100)
        self.assertEqual(sum(f['quantity'] for f in result), 50)
        self.assertLess(queries, 600, 'Coverage should share one ledger rather than querying the full demand set repeatedly')


    def test_existing_mto_move_starts_procurement_at_its_source(self):
        route = self.env['stock.route'].create({'name': 'Advisor upstream purchase'})
        self.env['stock.rule'].create({'name': 'Buy upstream of demand', 'route_id': route.id,
            'action': 'buy', 'location_dest_id': self.wh.lot_stock_id.id,
            'picking_type_id': self.wh.in_type_id.id, 'company_id': self.company.id})
        move = self.move(procure_method='make_to_order', route_ids=[Command.set(route.ids)])
        result = self.diagnose(move, 'procurement')
        self.assertIn('missing_supplier', [finding['code'] for finding in result])
        self.assertNotIn('no_pull_rule', [finding['code'] for finding in result])

    def test_manufacturing_order_component_requirements(self):
        root = self.env['product.product'].create({'name': 'Advisor MO assembly', 'is_storable': True})
        bom = self.bom(root, [(self.product, 2)])
        production = self.env['mrp.production'].create({'product_id': root.id, 'product_qty': 3,
            'product_uom_id': root.uom_id.id, 'bom_id': bom.id, 'company_id': self.company.id,
            'picking_type_id': self.wh.manu_type_id.id, 'location_src_id': self.wh.lot_stock_id.id})
        self.assertTrue(production.move_raw_ids)
        result = self.diagnose(production)
        component = next(f for f in result if f['product_id'] == self.product.id)
        self.assertEqual(component['quantity'], 6)
