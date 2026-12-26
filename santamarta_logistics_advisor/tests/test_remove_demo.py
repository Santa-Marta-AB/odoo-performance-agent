import importlib.util
from pathlib import Path

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'logistics_advisor')
class TestRemoveDemoNavigation(TransactionCase):
    def migration(self):
        path = next((Path(__file__).resolve().parents[1]/'migrations').glob('*/post-remove-demo-navigation.py'))
        spec = importlib.util.spec_from_file_location('logistics_remove_demo',path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr,'previous-version')

    def legacy_navigation(self):
        root = self.env.ref('santamarta_logistics_advisor.menu_logistics')
        product = self.env.ref('santamarta_logistics_advisor.product_demo',raise_if_not_found=False)
        if not product:
            product = self.env['product.product'].create({'name':'Legacy demo product','is_storable':True})
            self.xmlid('product_demo',product)
        action = self.env['ir.actions.act_window'].create({'name':'Demo shortage diagnosis',
            'res_model':'sm.logistics.diagnosis','view_mode':'form',
            'context':repr({'default_source_ref':f'product.product,{product.id}'})})
        self.xmlid('action_demo_diagnosis',action)
        menu = self.env['ir.ui.menu'].create({'name':'Demo diagnosis','parent_id':root.id,
            'action':f'ir.actions.act_window,{action.id}'})
        self.xmlid('menu_demo',menu)
        return product,action,menu

    def xmlid(self,name,record):
        self.env['ir.model.data'].create({'module':'santamarta_logistics_advisor','name':name,
            'model':record._name,'res_id':record.id,'noupdate':True})

    def test_removal_preserves_product_and_unrelated_same_name_menu(self):
        product,action,menu = self.legacy_navigation()
        original = product.read(['name','active','default_code'])
        unrelated_action = self.env['ir.actions.act_window'].create({'name':'Customer diagnostics',
            'res_model':'product.product','view_mode':'list,form'})
        unrelated = self.env['ir.ui.menu'].create({'name':'Demo diagnosis',
            'parent_id':menu.parent_id.id,'action':f'ir.actions.act_window,{unrelated_action.id}'})
        self.migration()
        self.assertFalse(menu.exists())
        self.assertFalse(action.exists())
        self.assertTrue(unrelated.exists())
        self.assertTrue(unrelated_action.exists())
        self.assertEqual(product.read(['name','active','default_code']),original)
        self.assertEqual(self.env.ref('santamarta_logistics_advisor.product_demo'),product)
        self.migration()
        self.assertEqual(product.read(['name','active','default_code']),original)

    def test_custom_menu_reusing_legacy_action_remains_valid(self):
        product,action,menu = self.legacy_navigation()
        custom = self.env['ir.ui.menu'].create({'name':'Customer retained shortcut',
            'parent_id':menu.parent_id.id,'action':f'ir.actions.act_window,{action.id}'})
        self.migration()
        self.assertFalse(menu.exists())
        self.assertTrue(action.exists())
        self.assertEqual(custom.action,action)
        self.assertTrue(product.exists())
