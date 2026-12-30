import csv
import hashlib
import io
import json
from datetime import datetime

from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from ..engine import analyze, evidence_values

OPTIONS = ['include_archived', 'require_reference', 'require_barcode', 'require_email', 'require_country', 'compare_companies', 'record_limit']
MAX_FINDINGS = 1500


def require_analyst(env):
    if not env.user.has_group('santamarta_master_data_check.group_analyst'):
        raise AccessError(_('The Master Data Check Analyst role is required.'))


class Scan(models.Model):
    _name = 'sm.mdc.scan'
    _description = 'Master data diagnosis'
    _order = 'id desc'

    name = fields.Char(required=True, default=lambda self: _('Master data diagnosis'))
    user_id = fields.Many2one('res.users', required=True, readonly=True, default=lambda s: s.env.user)
    company_ids = fields.Many2many('res.company', required=True, default=lambda s: s.env.companies)
    state = fields.Selection([('draft', 'Draft'), ('done', 'Completed')], default='draft', required=True, readonly=True)
    scanned_at = fields.Datetime(readonly=True)
    include_archived = fields.Boolean(default=False)
    require_reference = fields.Boolean(default=True, string='Require internal references')
    require_barcode = fields.Boolean(default=False, string='Require barcodes')
    require_email = fields.Boolean(default=False, string='Require contact email')
    require_country = fields.Boolean(default=False, string='Require contact country')
    compare_companies = fields.Boolean(default=True, string='Compare company-specific records')
    record_limit = fields.Integer(default=5000, required=True, string='Maximum records per model')
    finding_ids = fields.One2many('sm.mdc.finding', 'scan_id', readonly=True)
    summary = fields.Json(readonly=True)
    profile_key = fields.Char(readonly=True, index=True)
    scope_key = fields.Char(readonly=True, index=True)
    finding_count = fields.Integer(readonly=True)

    @api.constrains('company_ids', 'record_limit')
    def _check_configuration(self):
        for rec in self:
            if not rec.company_ids or not set(rec.company_ids.ids) <= set(self.env.companies.ids):
                raise AccessError(_('Choose only companies currently selected and authorized in Odoo.'))
            if not 100 <= rec.record_limit <= 20000:
                raise ValidationError(_('The record limit must be between 100 and 20,000 per model.'))

    @api.model_create_multi
    def create(self, vals_list):
        require_analyst(self.env)
        allowed = {'name', 'company_ids', *OPTIONS}
        if any(set(vals) - allowed for vals in vals_list):
            raise AccessError(_('Diagnosis results and ownership are managed by the application.'))
        return super().create([dict(vals, user_id=self.env.uid, state='draft') for vals in vals_list])

    def write(self, vals):
        require_analyst(self.env)
        if set(vals) - {'name', 'company_ids', *OPTIONS} or any(r.state != 'draft' for r in self):
            raise AccessError(_('Completed diagnoses are immutable. Create a new diagnosis with the desired settings.'))
        return super().write(vals)

    def _guard(self):
        self.ensure_one()
        require_analyst(self.env)
        self.check_access('read')
        if self.user_id != self.env.user or not set(self.company_ids.ids) <= set(self.env.companies.ids):
            raise AccessError(_('This diagnosis is outside your current company scope.'))

    def _read_source(self, model_name, names):
        model = self.env[model_name].with_context(active_test=False)
        model.check_access('read')
        domain = [('company_id', 'in', [False] + self.company_ids.ids)]
        if not self.include_archived:
            # Keep archived contacts available for the archived-parent relationship check.
            if model_name == 'product.product': domain.append(('active', '=', True))
        names = [name for name in names if name in model._fields]
        records = model.search(domain, order='id', limit=self.record_limit + 1)
        truncated = len(records) > self.record_limit
        rows = records[:self.record_limit].read(names)
        for row in rows:
            for key, value in list(row.items()):
                if model._fields.get(key) and model._fields[key].type == 'many2one':
                    row[key + '_label'] = value[1] if value else ''
                    row[key] = value[0] if value else False
        return rows, truncated

    def action_run(self):
        self._guard()
        self.check_access('write')
        if self.state != 'draft': raise UserError(_('Create a new diagnosis to refresh the snapshot.'))
        settings = {key: self[key] for key in OPTIONS}
        products, p_cut = self._read_source('product.product', [
            'name', 'display_name', 'company_id', 'active', 'default_code', 'barcode', 'uom_id',
            'type', 'sale_ok', 'purchase_ok', 'responsible_id'])
        contacts, c_cut = self._read_source('res.partner', [
            'name', 'display_name', 'company_id', 'active', 'parent_id', 'vat', 'email', 'phone',
            'country_id', 'street', 'user_id'])
        raw = analyze(products, contacts, settings)
        lookup = {'product.product': {r['id']: r for r in products}, 'res.partner': {r['id']: r for r in contacts}}
        findings = []
        for item in raw[:MAX_FINDINGS]:
            records = []
            for rid in item['record_ids'][:30]:
                row = lookup[item['model']][rid]
                records.append({'id': rid, 'name': row.get('display_name') or row['name'],
                    'company': row.get('company_id_label') or _('Shared'),
                    'owner': row.get('responsible_id_label') or row.get('user_id_label') or '',
                    'values': evidence_values(item['rule'], row, [lookup[item['model']][i] for i in item['record_ids']])})
            findings.append(dict(scan_id=self.id, code=item['rule'], name=item['title'],
                severity=item['severity'], certainty=item['certainty'], model_name=item['model'],
                reason=item['reason'], recommendation=item['recommendation'], details=item['details'],
                record_count=len(item['record_ids']), records=records))
        self.env['sm.mdc.finding']._save_results(findings)
        checked_products = [r for r in products if self.include_archived or r.get('active', True)]
        checked_contacts = [r for r in contacts if self.include_archived or r.get('active', True)]
        warnings = []
        if p_cut or c_cut:
            warnings.append(_('The record limit was reached. Results cover a sample and may omit matching records. Increase the limit or narrow the selected companies.'))
        if len(raw) > MAX_FINDINGS:
            warnings.append(_('The finding limit was reached. Narrow the scope before relying on counts or exporting.'))
        review_records = {(f['model'], rid) for f in raw if f['severity'] != 'info' for rid in f['record_ids']}
        summary = {'products': len(checked_products), 'contacts': len(checked_contacts),
            'records': len(checked_products) + len(checked_contacts), 'affected': len(review_records & ({('product.product', r['id']) for r in checked_products} | {('res.partner', r['id']) for r in checked_contacts})),
            'warning': sum(f['severity'] == 'warning' for f in raw),
            'notice': sum(f['severity'] == 'notice' for f in raw), 'info': sum(f['severity'] == 'info' for f in raw),
            'total_findings': len(raw), 'saved_findings': len(findings), 'warnings': warnings,
            'rules': {code: sum(f['rule'] == code for f in raw) for code in sorted({f['rule'] for f in raw})},
            'settings': settings, 'partial': bool(warnings)}
        scope = ','.join(map(str, sorted(self.company_ids.ids)))
        profile = hashlib.sha256(json.dumps([scope, settings], sort_keys=True).encode()).hexdigest()
        super(Scan, self).write({'summary': summary, 'state': 'done', 'scanned_at': fields.Datetime.now(),
            'scope_key': scope, 'profile_key': profile, 'finding_count': len(findings)})
        return {'type': 'ir.actions.client', 'tag': 'santamarta_master_data_check', 'params': {'scan_id': self.id}}

    @api.model
    def run_default(self):
        require_analyst(self.env)
        rec = self.create({'company_ids': [Command.set(self.env.companies.ids)]})
        rec.action_run()
        return rec.id

    @api.model
    def dashboard(self, scan_id=False):
        require_analyst(self.env)
        scope = ','.join(map(str, sorted(self.env.companies.ids)))
        if scan_id:
            rec = self.browse(int(scan_id)).exists()
            if not rec: raise UserError(_('This diagnosis no longer exists.'))
            rec._guard()
        else:
            rec = self.search([('state', '=', 'done'), ('scope_key', '=', scope)], limit=1)
        companies = [{'id': c.id, 'name': c.name} for c in self.env.companies]
        if not rec: return {'scan': False, 'companies': companies, 'history': [], 'findings': []}
        if rec.state != 'done': raise UserError(_('Run this diagnosis first.'))
        rec._guard()
        history = self.search([('state', '=', 'done'), ('profile_key', '=', rec.profile_key)], limit=8)
        return {'companies': [{'id': c.id, 'name': c.name} for c in rec.company_ids], 'scan': {'id': rec.id, 'name': rec.name,
            'date': fields.Datetime.to_string(rec.scanned_at), 'summary': rec.summary,
            'companies': rec.company_ids.mapped('name')},
            'history': [{'id': h.id, 'date': fields.Datetime.to_string(h.scanned_at),
                'count': h.summary.get('total_findings', 0)} for h in reversed(history)],
            'findings': [{'id': f.id, 'title': f.name, 'code': f.code, 'severity': f.severity,
                'certainty': f.certainty, 'model': f.model_name, 'reason': f.reason,
                'recommendation': f.recommendation, 'details': f.details, 'status': f.status,
                'count': f.record_count, 'records': f.records} for f in rec.finding_ids]}

    def export_csv(self):
        self._guard()
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        writer.writerow(['Diagnosis', 'Collected UTC', 'Companies', 'Rule', 'Finding', 'Category',
            'Evidence', 'Status', 'Affected records', 'Reason', 'Recommendation', 'Details', 'Records shown (maximum 30)', 'Coverage', 'Coverage notes'])
        def safe(value):
            value = str(value or '')
            return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value
        for f in self.finding_ids:
            writer.writerow([safe(v) for v in [self.name, fields.Datetime.to_string(self.scanned_at),
                ', '.join(self.company_ids.mapped('name')), f.code, f.name, f.severity, f.certainty, f.status,
                f.record_count, f.reason, f.recommendation, f.details,
                '; '.join('%s [%s] #%s | %s' % (r['name'], r['company'], r['id'], ', '.join(v['label']+': '+v['value'] for v in r.get('values', []))) for r in f.records),
                'Partial' if (self.summary or {}).get('partial') else 'Within configured limits',
                ' '.join((self.summary or {}).get('warnings', []))]])
        return {'filename': 'master-data-check-%s.csv' % self.id, 'content': output.getvalue(),
            'partial': bool((self.summary or {}).get('partial'))}


class Finding(models.Model):
    _name = 'sm.mdc.finding'
    _description = 'Master data finding'
    _order = 'id'

    scan_id = fields.Many2one('sm.mdc.scan', required=True, ondelete='cascade', index=True)
    name = fields.Char(required=True, readonly=True)
    code = fields.Char(required=True, readonly=True)
    severity = fields.Selection([('warning', 'Review'), ('notice', 'Data gap'), ('info', 'Comparison')], required=True, readonly=True)
    certainty = fields.Char(readonly=True, string='Evidence')
    model_name = fields.Char(readonly=True)
    reason = fields.Text(readonly=True)
    recommendation = fields.Text(readonly=True)
    details = fields.Text(readonly=True)
    records = fields.Json(readonly=True)
    record_count = fields.Integer(readonly=True)
    status = fields.Selection([('open', 'Open'), ('reviewed', 'Reviewed'), ('dismissed', 'Dismissed')], required=True, default='open')

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Findings are created only by a diagnosis.'))

    @api.model
    def _save_results(self, vals_list):
        return super().create(vals_list)

    def write(self, vals):
        require_analyst(self.env)
        if set(vals) != {'status'}: raise AccessError(_('Only the review status of a finding can be changed.'))
        for rec in self: rec.scan_id._guard()
        return super().write(vals)

    def unlink(self):
        raise AccessError(_('Delete the diagnosis to remove its findings.'))

    def action_open_records(self, record_id=False):
        self.ensure_one()
        self.scan_id._guard()
        if self.model_name not in ['product.product', 'res.partner']: raise AccessError(_('Unsupported source model.'))
        ids = [r['id'] for r in (self.records or [])]
        if record_id:
            if record_id not in ids: raise AccessError(_('This record is not part of this finding.'))
            ids = [record_id]
        domain = [('id', 'in', ids), ('company_id', 'in', [False] + self.scan_id.company_ids.ids)]
        visible = self.env[self.model_name].with_context(active_test=False).search(domain)
        if not visible: raise UserError(_('The records are no longer available with your current permissions.'))
        return {'type': 'ir.actions.act_window', 'name': self.name, 'res_model': self.model_name,
            'view_mode': 'form' if record_id else 'list,form',
            'views': [(False, 'form')] if record_id else [(False, 'list'), (False, 'form')],
            'res_id': visible.id if record_id else False, 'domain': [('id', 'in', visible.ids)], 'context': {'active_test': False}}
