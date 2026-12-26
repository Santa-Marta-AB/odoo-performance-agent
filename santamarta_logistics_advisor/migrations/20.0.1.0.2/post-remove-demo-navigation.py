"""Retire the old demo entry without deleting or archiving any product."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    root = env.ref('santamarta_logistics_advisor.menu_logistics', raise_if_not_found=False)
    menu = env.ref('santamarta_logistics_advisor.menu_demo', raise_if_not_found=False)
    if menu and menu._name == 'ir.ui.menu' and root and menu.parent_id == root:
        menu.unlink()
    action = env.ref('santamarta_logistics_advisor.action_demo_diagnosis', raise_if_not_found=False)
    if action and action._name == 'ir.actions.act_window' and action.res_model == 'sm.logistics.diagnosis':
        # Preserve a customer's own menu if it reuses this action.
        if not env['ir.ui.menu'].search_count([('action', '=', f'ir.actions.act_window,{action.id}')]):
            action.unlink()
