import csv
import io
from unittest.mock import patch
from odoo import Command
from odoo.exceptions import AccessError, ValidationError, UserError
from odoo.tests import TransactionCase, tagged
from ..engine import analyze, email_key


@tagged('post_install', '-at_install', 'master_data_check')
class TestMasterDataCheck(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.a, cls.b = cls.env['res.company'].create([
            {'name': 'MDC laboratory A', 'country_id': False}, {'name': 'MDC laboratory B', 'country_id': False}])
        def actor(login, analyst=True):
            groups=[cls.env.ref('base.group_user').id]
            if analyst: groups.append(cls.env.ref('santamarta_master_data_check.group_analyst').id)
            return cls.env['res.users'].with_context(no_reset_password=True).create({
                'name': login, 'login': login, 'email': False, 'company_id': cls.a.id,
                'company_ids': [Command.set((cls.a|cls.b).ids)], 'group_ids':[Command.set(groups)]})
        cls.actor=actor('mdc_analyst'); cls.other=actor('mdc_other'); cls.outsider=actor('mdc_outsider',False)
        cls.uenv=cls.env(user=cls.actor.id,context=dict(cls.env.context,allowed_company_ids=(cls.a|cls.b).ids))
        assert not cls.uenv.su
        cls.pa,cls.pb=cls.env['product.product'].create([
            {'name':'MDC item','default_code':'MDC-SAME','company_id':cls.a.id,'sale_ok':True},
            {'name':'MDC item','default_code':'MDC-SAME','company_id':cls.b.id,'sale_ok':False}])
        cls.gap=cls.env['product.product'].create({'name':'MDC gap','default_code':False,'company_id':cls.a.id})
        cls.contact=cls.env['res.partner'].create({'name':'MDC contact','company_id':cls.a.id,'email':False})

    def scan(self, **vals):
        return self.uenv['sm.mdc.scan'].create(dict({'company_ids':[Command.set((self.a|self.b).ids)],'record_limit':100},**vals))

    def rules(self, products=None, contacts=None, **settings):
        return analyze(products or [], contacts or [], settings)

    def test_optional_requirements_are_off(self):
        self.assertFalse(self.rules(products=[{'id':1,'default_code':'P'}],contacts=[{'id':2,'name':'Contact'}]))

    def test_same_company_reference_is_review(self):
        rows=[{'id':i,'company_id':1,'default_code':'P'} for i in [1,2]]
        f=self.rules(products=rows)[0]
        self.assertEqual(f['rule'],'product_reference');self.assertEqual(f['severity'],'warning')
        self.assertIn('intentional',f['recommendation'])

    def test_cross_company_is_not_duplicate(self):
        rows=[{'id':1,'company_id':1,'default_code':'P','name':'Item','sale_ok':True},
              {'id':2,'company_id':2,'default_code':'P','name':'Item','sale_ok':False}]
        f=self.rules(products=rows)
        self.assertEqual([x['rule'] for x in f],['product_company_difference'])
        self.assertEqual(f[0]['severity'],'info')

    def test_shared_and_company_records_are_not_duplicate(self):
        self.assertFalse(self.rules(products=[{'id':1,'company_id':False,'default_code':'P'},
            {'id':2,'company_id':1,'default_code':'P'}]))

    def test_children_are_excluded_from_identity_matches(self):
        roots=[{'id':1,'name':'Company','vat':'SE123','email':'a@example.invalid'}]
        child={'id':2,'name':'Company','vat':'SE123','email':'a@example.invalid','parent_id':1}
        self.assertFalse(self.rules(contacts=roots+[child]))

    def test_tax_country_context(self):
        rows=[{'id':1,'vat':'123','country_id':1},{'id':2,'vat':'123','country_id':2}]
        self.assertFalse(self.rules(contacts=rows))

    def test_same_company_tax_is_review_not_merge(self):
        rows=[{'id':i,'vat':'SE 123','company_id':1,'country_id':1} for i in [1,2]]
        f=self.rules(contacts=rows)[0]
        self.assertEqual(f['rule'],'contact_tax');self.assertIn('does not prove',f['recommendation'])

    def test_name_email_normalization(self):
        f=self.rules(contacts=[{'id':1,'name':'CAFÉ AB','email':'Hello@example.invalid'},
            {'id':2,'name':' Cafe  AB ','email':'hello@example.invalid'}])
        self.assertEqual(f[0]['rule'],'contact_identity')

    def test_email_validation_is_conservative(self):
        self.assertEqual(email_key('Display Name <person@example.invalid>'),'person@example.invalid')
        self.assertEqual(email_key('local@intranet'),'local@intranet')
        self.assertFalse(email_key('broken address'))
        self.assertEqual(self.rules(contacts=[{'id':1,'email':'broken address'}])[0]['rule'],'email_format')

    def test_archived_parent_relationship(self):
        f=self.rules(contacts=[{'id':1,'name':'Parent','active':False},{'id':2,'name':'Child','parent_id':1,'active':True}])
        self.assertEqual(f[0]['rule'],'archived_parent')

    def test_archived_products_not_in_default_checks(self):
        self.assertFalse(self.rules(products=[{'id':1,'active':False}]))
        self.assertEqual(self.rules(products=[{'id':1,'active':False}],include_archived=True)[0]['rule'],'missing_reference')

    def test_custom_requirement(self):
        rows=[{'id':1,'default_code':'P'}]
        self.assertFalse(self.rules(products=rows))
        self.assertEqual(self.rules(products=rows,require_barcode=True)[0]['rule'],'missing_barcode')

    def test_run_is_read_only_for_sources(self):
        scan=self.scan(require_email=True)
        classes=[type(self.env[m]) for m in ['product.product','product.template','res.partner']]
        # Any source mutation is an error, even if it would otherwise be rolled back.
        from contextlib import ExitStack
        with ExitStack() as stack:
            for cls in classes:
                for method in ['write','create','unlink']:
                    stack.enter_context(patch.object(cls,method,side_effect=AssertionError('Source mutation')))
            scan.action_run()
        self.assertEqual(scan.state,'done');self.assertTrue(scan.finding_ids)
        self.assertTrue(scan.summary['records'])

    def test_another_analyst_cannot_read_or_export(self):
        scan=self.scan();scan.action_run()
        other=scan.with_user(self.other)
        with self.assertRaises(AccessError):other.read(['summary'])
        with self.assertRaises(AccessError):other.export_csv()
        self.assertFalse(self.uenv(user=self.other.id)['sm.mdc.scan'].search([('id','=',scan.id)]))

    def test_all_companies_required_not_just_intersection(self):
        scan=self.scan();scan.action_run()
        narrowed=scan.with_context(allowed_company_ids=[self.a.id])
        with self.assertRaises(AccessError):narrowed.read(['summary'])
        with self.assertRaises(AccessError):narrowed.export_csv()
        self.assertFalse(narrowed.search([('id','=',scan.id)]))
        with self.assertRaises(AccessError):scan.finding_ids.with_context(allowed_company_ids=[self.a.id]).read(['name'])

    def test_cannot_select_unselected_company(self):
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.uenv(context=dict(self.uenv.context,allowed_company_ids=[self.a.id]))['sm.mdc.scan'].create({'company_ids':[Command.set([self.b.id])]})

    def test_outsider_even_with_forged_context(self):
        with self.assertRaises(AccessError):
            self.uenv(user=self.outsider.id)['sm.mdc.scan'].with_context(sm_mdc_internal=True).run_default()

    def test_results_cannot_be_forged(self):
        with self.assertRaises(AccessError):self.scan(summary={'records':999})
        scan=self.scan()
        with self.assertRaises(AccessError):scan.write({'state':'done'})
        scan.action_run()
        with self.assertRaises(AccessError):scan.write({'require_email':True})
        with self.assertRaises(AccessError):self.uenv['sm.mdc.finding'].create({'scan_id':scan.id,'name':'Fake'})
        with self.assertRaises(AccessError):scan.finding_ids[:1].write({'records':[{'id':1}]})

    def test_triage_does_not_change_findings_or_sources(self):
        scan=self.scan();scan.action_run()
        f=scan.finding_ids[:1];before=f.records
        f.write({'status':'reviewed'});self.assertEqual(f.status,'reviewed');self.assertEqual(f.records,before)
        f.write({'status':'open'});self.assertEqual(f.status,'open')

    def test_export_is_formula_escaped(self):
        scan=self.scan(name='=HYPERLINK("bad")');scan.action_run()
        rows=list(csv.reader(io.StringIO(scan.export_csv()['content'])))
        self.assertTrue(rows[1][0].startswith("'="))

    def test_limits_are_explicit(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():self.scan(record_limit=20)
        scan=self.scan();scan.action_run()
        self.assertIn('partial',scan.summary)
        self.assertLessEqual(scan.summary['affected'],scan.summary['records'])

    def test_dashboard_returns_only_owned_completed_snapshots(self):
        self.scan()
        self.assertFalse(self.uenv['sm.mdc.scan'].dashboard()['scan'])
        scan=self.scan();scan.action_run()
        result=self.uenv['sm.mdc.scan'].dashboard(scan.id)
        self.assertEqual(result['scan']['id'],scan.id);self.assertEqual(len(result['history']),1)

    def test_completed_scan_cannot_be_reused(self):
        scan=self.scan();scan.action_run()
        with self.assertRaises(UserError):scan.action_run()

    def test_current_source_access_on_open(self):
        scan=self.scan();scan.action_run()
        f=scan.finding_ids.filtered(lambda f:f.code=='missing_reference' and any(r['id']==self.gap.id for r in f.records))[:1]
        action=f.action_open_records();self.assertEqual(action['res_model'],'product.product')
        self.assertEqual(action['views'],[(False,'list'),(False,'form')])
        self.assertIn(self.gap.id,action['domain'][0][2])

    def test_partial_coverage_is_visible_and_exported(self):
        self.env['product.product'].create([{'name':'MDC limited %s' % i,'company_id':self.a.id} for i in range(105)])
        scan=self.scan();scan.action_run()
        self.assertTrue(scan.summary['partial']);self.assertTrue(scan.summary['warnings'])
        self.assertEqual(scan.summary['products'],100)
        rows=list(csv.reader(io.StringIO(scan.export_csv()['content'])))
        self.assertEqual(rows[1][-2],'Partial');self.assertTrue(rows[1][-1])

    def test_history_does_not_mix_different_settings(self):
        first=self.scan();first.action_run()
        second=self.scan(require_email=True);second.action_run()
        result=self.uenv['sm.mdc.scan'].dashboard(second.id)
        self.assertEqual([x['id'] for x in result['history']],[second.id])

    def test_no_cross_company_contact_duplicate_warning(self):
        f=self.rules(contacts=[{'id':1,'company_id':1,'country_id':1,'vat':'AB123','name':'Local A'},
            {'id':2,'company_id':2,'country_id':1,'vat':'AB123','name':'Local B'}])
        self.assertEqual([x['rule'] for x in f],['contact_company_difference'])
        self.assertEqual(f[0]['severity'],'info')

    def test_explicit_snapshot_displays_its_own_scope(self):
        scan=self.scan(company_ids=[Command.set([self.a.id])]);scan.action_run()
        result=self.uenv['sm.mdc.scan'].dashboard(scan.id)
        self.assertEqual([x['id'] for x in result['companies']],[self.a.id])

    def test_evidence_keeps_collected_values_after_source_changes(self):
        scan=self.scan();scan.action_run()
        finding=scan.finding_ids.filtered(lambda f:f.code=='product_company_difference' and any(r['id']==self.pa.id for r in f.records))[:1]
        row=next(r for r in finding.records if r['id']==self.pa.id)
        captured={v['field']:v for v in row['values']}
        self.assertEqual(captured['default_code']['value'],'MDC-SAME')
        self.assertEqual(captured['sale_ok']['value'],'Yes')
        self.assertTrue(captured['sale_ok']['different'])
        self.pa.write({'default_code':'MDC-CHANGED','sale_ok':False})
        row=next(r for r in finding.records if r['id']==self.pa.id)
        self.assertEqual({v['field']:v['value'] for v in row['values']}['default_code'],'MDC-SAME')
        self.assertIn('Internal reference: MDC-SAME',scan.export_csv()['content'])

    def test_missing_value_is_explicit_and_false_boolean_is_not_missing(self):
        from ..engine import evidence_values
        row={'id':1,'default_code':False,'sale_ok':False,'purchase_ok':True}
        self.assertTrue(evidence_values('missing_reference',row,[row])[0]['missing'])
        self.assertEqual(evidence_values('missing_reference',row,[row])[0]['value'],'Not set')
        fields={v['field']:v for v in evidence_values('product_company_difference',row,[row])}
        self.assertEqual(fields['sale_ok']['value'],'No');self.assertFalse(fields['sale_ok']['missing'])

    def test_open_one_source_record_is_membership_checked(self):
        scan=self.scan();scan.action_run()
        finding=scan.finding_ids.filtered(lambda f:f.code=='product_company_difference' and any(r['id']==self.pa.id for r in f.records))[:1]
        action=finding.action_open_records(self.pa.id)
        self.assertEqual(action['views'],[(False,'form')]);self.assertEqual(action['res_id'],self.pa.id)
        with self.assertRaises(AccessError):finding.action_open_records(self.gap.id)
