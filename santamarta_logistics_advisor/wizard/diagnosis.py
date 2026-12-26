from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from ..models.engine import ANALYZERS, SOURCES, SEVERITIES, CONFIDENCE, reference_access_domain
from odoo.fields import Domain

REFERENCES = SOURCES + [
    ('stock.rule', 'Stock rule'), ('mrp.bom', 'Bill of materials'),
    ('product.supplierinfo', 'Vendor price'), ('stock.warehouse.orderpoint', 'Reordering rule'),
]


class LogisticsDiagnosis(models.TransientModel):
    _name = 'sm.logistics.diagnosis'
    _inherit = 'sm.logistics.live.access'
    _description = 'Logistics diagnosis'
    _order = 'id desc'

    name = fields.Char(default='Logistics diagnosis', readonly=True)
    source_ref = fields.Reference(lambda self: SOURCES, string='Document or product', required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    warehouse_id = fields.Many2one('stock.warehouse', required=True,
        domain="[('company_id', '=', company_id)]", check_company=True)
    analyzer = fields.Selection(lambda self: [('all', 'All analyzers')] + self.env['sm.logistics.engine']._analyzer_selection(), default='all', required=True)
    quantity = fields.Float(default=1, required=True, help='Hypothetical quantity for a product diagnosis, in its stock unit.')
    deadline = fields.Datetime(help='Optional required date. Stored document deadlines are used when available.')
    result_limit = fields.Integer(default=200, required=True)
    line_ids = fields.One2many('sm.logistics.diagnosis.line', 'diagnosis_id', readonly=True)
    checked_at = fields.Datetime(readonly=True)
    status = fields.Selection([('draft', 'Ready to diagnose'), ('done', 'Completed')], default='draft', readonly=True)

    @api.model
    def _logistics_access_domain(self):
        domain = super()._logistics_access_domain()
        if self.env.su:
            return domain
        return domain & reference_access_domain(self.env, 'source_ref', SOURCES)

    @api.model
    def default_get(self, names):
        values = super().default_get(names)
        model = self.env.context.get('active_model')
        active_id = self.env.context.get('active_id')
        company = self.env.company
        if model in dict(SOURCES) and active_id:
            record = self.env[model].browse(active_id).exists()
            record.check_access('read')
            if record and 'company_id' in record._fields and record.company_id:
                company = record.company_id
            values.update(source_ref='%s,%s' % (model, active_id), company_id=company.id)
        if 'warehouse_id' in names:
            values['warehouse_id'] = self.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1).id
        return values

    @api.onchange('company_id')
    def _onchange_company(self):
        self.warehouse_id = self.env['stock.warehouse'].search([('company_id', '=', self.company_id.id)], limit=1)

    def action_diagnose(self):
        self.ensure_one()
        self.check_access('write')
        if not self.source_ref:
            raise UserError(_('Select a document or product.'))
        findings = self.env['sm.logistics.engine'].diagnose(self.source_ref, self.company_id,
            self.warehouse_id, None if self.analyzer == 'all' else [self.analyzer],
            self.quantity, self.deadline, self.result_limit)
        self.line_ids.unlink()
        self.env['sm.logistics.diagnosis.line'].create([
            dict(finding, diagnosis_id=self.id) for finding in findings])
        self.write({'checked_at': fields.Datetime.now(), 'status': 'done',
                    'name': _('Diagnosis — %s', self.source_ref.display_name)})
        return {'type': 'ir.actions.act_window', 'res_model': self._name,
                'res_id': self.id, 'view_mode': 'form', 'target': 'current'}


class LogisticsDiagnosisLine(models.TransientModel):
    _name = 'sm.logistics.diagnosis.line'
    _inherit = 'sm.logistics.live.access'
    _description = 'Logistics finding and evidence'
    _rec_name = 'title'
    _order = 'id'

    diagnosis_id = fields.Many2one('sm.logistics.diagnosis', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='diagnosis_id.company_id', store=True)
    analyzer = fields.Selection(lambda self: self.env['sm.logistics.engine']._analyzer_selection(), required=True)
    code = fields.Char(required=True)
    title = fields.Char(required=True)
    severity = fields.Selection(lambda self: SEVERITIES, required=True)
    confidence = fields.Selection(lambda self: CONFIDENCE, required=True)
    observed = fields.Text(required=True)
    explanation = fields.Text(required=True)
    evidence = fields.Text(required=True)
    advice = fields.Text(required=True)
    source_ref = fields.Reference(lambda self: REFERENCES, string='Evidence record')
    product_id = fields.Many2one('product.product')
    quantity = fields.Float(string='Affected quantity (stock unit)')
    relevant_date = fields.Datetime()

    @api.model
    def _logistics_access_domain(self):
        domain = super()._logistics_access_domain()
        if self.env.su:
            return domain
        return domain & Domain('diagnosis_id', 'in', self.env['sm.logistics.diagnosis']._search([])) & reference_access_domain(self.env, 'source_ref', REFERENCES)

    def action_open_source(self):
        self.ensure_one()
        self.check_access('read')
        record = self.source_ref.exists() if self.source_ref else False
        if not record:
            raise UserError(_('The evidence record no longer exists.'))
        record.check_access('read')
        if 'company_id' in record._fields and record.company_id and record.company_id not in self.env.companies:
            raise AccessError(_('The evidence belongs to another company.'))
        return {'type': 'ir.actions.act_window', 'res_model': record._name,
                'res_id': record.id, 'view_mode': 'form', 'target': 'current'}
