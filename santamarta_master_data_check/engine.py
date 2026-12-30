"""Pure, deterministic checks. No Odoo access, writes, network or record merging."""
from collections import defaultdict
from email.utils import parseaddr
import re
import unicodedata

RULES = {
    'product_reference': ('Repeated internal reference', 'warning', 'Identifier match',
        'Several product variants in the same company scope use this internal reference.',
        'Review whether the reference should identify one variant. Reuse may be intentional; do not merge on this evidence alone.'),
    'product_barcode': ('Repeated barcode', 'warning', 'Identifier match',
        'Several product variants in the same company scope use this barcode.',
        'Check the physical items and barcode assignment before changing any record.'),
    'missing_reference': ('Missing internal reference', 'notice', 'Configured requirement',
        'A product variant has no internal reference.',
        'Assign a reference if your identification policy requires it. This is a data gap, not an Odoo validation error.'),
    'missing_barcode': ('Missing barcode', 'notice', 'Configured requirement',
        'A product variant has no barcode, and the diagnosis requires barcodes.',
        'Check whether this product needs a barcode under your policy; services may legitimately have none.'),
    'contact_tax': ('Repeated tax identifier', 'warning', 'Identifier match',
        'Several independent contacts in the same company scope have the same normalized tax identifier.',
        'Review legal identities and branch relationships. A shared tax identifier does not prove that records should be merged.'),
    'contact_identity': ('Possible duplicate contacts', 'warning', 'Possible match',
        'Independent contacts in the same company scope share a normalized name and email address.',
        'Compare addresses, commercial roles and transaction history. Similar contacts can be legitimate.'),
    'email_format': ('Email format to review', 'warning', 'Format check',
        'The email value could not be recognized as one simple email address.',
        'Review the address and intended recipients. This check does not verify delivery or domain ownership.'),
    'missing_email': ('Missing email', 'notice', 'Configured requirement',
        'An independent contact has no email, and the diagnosis requires email addresses.',
        'Complete the email if needed for your process; not every customer or supplier requires one.'),
    'missing_country': ('Missing country', 'notice', 'Configured requirement',
        'An independent contact has no country, and the diagnosis requires countries.',
        'Confirm the appropriate country; do not infer it from a name alone.'),
    'archived_parent': ('Active contact under an archived parent', 'warning', 'Relationship check',
        'An active contact is linked to an archived parent visible in the diagnosis scope.',
        'Check whether the contact should remain operational or be linked to a different active entity.'),
    'product_company_difference': ('Product differences across companies', 'info', 'Comparison only',
        'Products in different companies share an internal reference and normalized name, but selected settings differ.',
        'Confirm whether local differences are intentional. These records are comparable candidates, not established duplicates.'),
    'contact_company_difference': ('Contact differences across companies', 'info', 'Comparison only',
        'Independent contacts in different companies share a normalized tax identifier, but selected details differ.',
        'Separate company-specific contacts may be intentional. Review differences without merging or changing company ownership.'),
}


def normalized(value):
    value = unicodedata.normalize('NFKD', str(value or '')).casefold()
    return ' '.join(''.join(c for c in value if not unicodedata.combining(c)).split())


def tax_key(row):
    value = re.sub(r'[^A-Z0-9]', '', str(row.get('vat') or '').upper())
    # Country context prevents country-local tax numbers from colliding internationally.
    return (row.get('country_id') or 0, value) if value else None


def email_key(value):
    value = str(value or '').strip()
    address = parseaddr(value)[1]
    return address.casefold() if re.fullmatch(r'[^\s@<>;,]+@[^\s@<>;,]+', address) else ''


def analyze(products, contacts, settings):
    """Return scoped findings. Company=False is its own shared-record scope.

    Cross-company identifier reuse is ONLY an informational comparison, never a
    duplicate warning. Children are excluded from contact identity comparisons.
    """
    include_archived = settings.get('include_archived', False)
    p_rows = [r for r in products if include_archived or r.get('active', True)]
    c_rows = [r for r in contacts if include_archived or r.get('active', True)]
    roots = [r for r in c_rows if not r.get('parent_id')]
    findings = []

    def emit(rule, model, records, details=''):
        title, severity, certainty, reason, advice = RULES[rule]
        findings.append(dict(rule=rule, title=title, severity=severity, certainty=certainty,
            model=model, record_ids=[r['id'] for r in records], reason=reason,
            recommendation=advice, details=details))

    def repeated(rows, key, rule, model):
        groups = defaultdict(list)
        for row in rows:
            value = key(row)
            if value: groups[(row.get('company_id') or 0, value)].append(row)
        for group in groups.values():
            if len(group) > 1: emit(rule, model, group)

    repeated(p_rows, lambda r: str(r.get('default_code') or '').strip(), 'product_reference', 'product.product')
    repeated(p_rows, lambda r: str(r.get('barcode') or '').strip(), 'product_barcode', 'product.product')
    repeated(roots, tax_key, 'contact_tax', 'res.partner')
    repeated(roots, lambda r: (normalized(r.get('name')), email_key(r.get('email')))
        if normalized(r.get('name')) and email_key(r.get('email')) else None, 'contact_identity', 'res.partner')
    for row in p_rows:
        if settings.get('require_reference', True) and not str(row.get('default_code') or '').strip():
            emit('missing_reference', 'product.product', [row])
        if settings.get('require_barcode', False) and not str(row.get('barcode') or '').strip():
            emit('missing_barcode', 'product.product', [row])
    for row in roots:
        if row.get('email') and not email_key(row['email']): emit('email_format', 'res.partner', [row])
        if settings.get('require_email', False) and not row.get('email'): emit('missing_email', 'res.partner', [row])
        if settings.get('require_country', False) and not row.get('country_id'): emit('missing_country', 'res.partner', [row])
    parents = {r['id']: r for r in contacts}
    for row in c_rows:
        parent = parents.get(row.get('parent_id'))
        if row.get('active', True) and parent and not parent.get('active', True): emit('archived_parent', 'res.partner', [row, parent])

    if settings.get('compare_companies', True):
        def differences(rows, key, fields, rule, model):
            groups = defaultdict(list)
            for row in rows:
                value = key(row)
                if value and row.get('company_id'): groups[value].append(row)
            for group in groups.values():
                if len({r['company_id'] for r in group}) < 2: continue
                changed = [label for field, label in fields if len({str(r.get(field) or '') for r in group}) > 1]
                if changed: emit(rule, model, group, 'Different fields: '+', '.join(changed)+'.')
        differences(p_rows, lambda r: (str(r.get('default_code') or '').strip(), normalized(r.get('name')))
            if r.get('default_code') and normalized(r.get('name')) else None,
            [('uom_id','Unit of measure'),('type','Product type'),('barcode','Barcode'),('sale_ok','Sales enabled'),('purchase_ok','Purchases enabled')],
            'product_company_difference','product.product')
        differences(roots,tax_key,[('name','Name'),('email','Email'),('phone','Phone'),('street','Street')],
            'contact_company_difference','res.partner')
    return findings


# Only fields already read under the analyst's native access are captured.
EVIDENCE_FIELDS = {
    'product_reference': [('default_code', 'Internal reference'), ('barcode', 'Barcode')],
    'product_barcode': [('barcode', 'Barcode'), ('default_code', 'Internal reference')],
    'missing_reference': [('default_code', 'Internal reference'), ('barcode', 'Barcode')],
    'missing_barcode': [('barcode', 'Barcode'), ('default_code', 'Internal reference')],
    'contact_tax': [('vat', 'Tax identifier'), ('country_id', 'Country'), ('email', 'Email')],
    'contact_identity': [('email', 'Email'), ('phone', 'Phone'), ('street', 'Street')],
    'email_format': [('email', 'Email')],
    'missing_email': [('email', 'Email'), ('phone', 'Phone')],
    'missing_country': [('country_id', 'Country'), ('street', 'Street')],
    'archived_parent': [('active', 'Record status'), ('parent_id', 'Parent contact')],
    'product_company_difference': [('default_code', 'Internal reference'), ('barcode', 'Barcode'),
        ('uom_id', 'Unit of measure'), ('type', 'Product type'), ('sale_ok', 'Sales enabled'), ('purchase_ok', 'Purchases enabled')],
    'contact_company_difference': [('vat', 'Tax identifier'), ('name', 'Name'), ('email', 'Email'), ('phone', 'Phone'), ('street', 'Street')],
}


def evidence_values(rule, row, peers):
    """Store the values as seen at collection time, never silently fetch live data."""
    result = []
    for key, label in EVIDENCE_FIELDS[rule]:
        raw = row.get(key)
        boolean = key in ['active', 'sale_ok', 'purchase_ok']
        missing = not boolean and (raw is False or raw is None or not str(raw).strip())
        if key == 'active': value = 'Active' if raw else 'Archived'
        elif boolean: value = 'Yes' if raw else 'No'
        elif missing: value = 'Not set'
        elif key+'_label' in row: value = row[key+'_label']
        elif key == 'type': value = {'consu':'Goods', 'service':'Service'}.get(raw, str(raw))
        else: value = str(raw)
        changed = rule.endswith('_company_difference') and len({str(p.get(key)) for p in peers}) > 1
        result.append({'field':key,'label':label,'value':value,'missing':missing,'different':changed})
    return result
