"""Read-only diagnosis. Never call procurement execution or stock mutation APIs."""
from collections import defaultdict
import time

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import SQL, LazyTranslate, format_datetime

_lt = LazyTranslate(__name__)

ANALYZERS = [
    ('procurement', _lt('Procurement Doctor')), ('shortage', _lt('Shortage Analyzer')),
    ('reservation', _lt('Reservation Analyzer')), ('flow', _lt('Document Flow')),
    ('risk', _lt('Delivery Risk Monitor')),
]
SOURCES = [
    ('product.product', _lt('Product variant')), ('product.template', _lt('Product')),
    ('sale.order', _lt('Sales order')), ('purchase.order', _lt('Purchase order')),
    ('mrp.production', _lt('Manufacturing order')), ('stock.move', _lt('Stock move')),
    ('stock.picking', _lt('Transfer')),
]
SEVERITIES = [('info', _lt('Information')), ('warning', _lt('Warning')), ('critical', _lt('Critical'))]
CONFIDENCE = [('confirmed', _lt('Confirmed')), ('inferred', _lt('Inferred')), ('undetermined', _lt('Undetermined'))]


def reference_access_domain(env, field_name, references):
    """Keep cached diagnoses subject to the live access rules of their evidence."""
    domains = []
    for model_name, label in references:
        model = env[model_name].with_context(active_test=False)
        if not model.has_access('read'):
            continue
        query = model._search([])
        values = query.select(SQL("%s || ',' || %s::text", model_name, SQL.identifier(query.table, 'id')))
        domains.append(Domain(field_name, 'in', values))
    return Domain.OR(domains)


class LogisticsEngine(models.AbstractModel):
    _name = 'sm.logistics.engine'
    _description = 'Local logistics diagnosis engine'

    @api.model
    def _analyzer_selection(self):
        return ANALYZERS

    @api.model
    def _finding(self, analyzer, code, title, observed, explanation, advice,
                 record, product=False, quantity=0, date=False, severity='warning',
                 confidence='confirmed', evidence=False):
        record.check_access('read')
        return {
            'analyzer': analyzer, 'code': code, 'title': title,
            'observed': observed, 'explanation': explanation, 'advice': advice,
            'evidence': evidence or _('%(model)s: %(name)s (ID %(id)s)',
                model=record._description, name=record.display_name, id=record.id),
            'source_ref': '%s,%s' % (record._name, record.id),
            'product_id': product.id if product else False,
            'quantity': quantity, 'relevant_date': date,
            'severity': severity, 'confidence': confidence,
        }

    @api.model
    def diagnose(self, source, company, warehouse, analyzers=None, quantity=1, deadline=False, limit=200):
        if source._name not in dict(SOURCES) or len(source) != 1 or not source.exists():
            raise UserError(_('Select one supported document or product.'))
        source = source.with_env(self.env)
        company = company.with_env(self.env)
        warehouse = warehouse.with_env(self.env)
        source.check_access('read')
        company.check_access('read')
        if source._name == 'product.product' and source.company_id and source.company_id != company:
            raise AccessError(_('The product belongs to another company.'))
        if company not in self.env.companies:
            raise AccessError(_('Select an allowed company.'))
        if not warehouse or warehouse.company_id != company:
            raise UserError(_('Select a warehouse in the selected company.'))
        warehouse.check_access('read')
        if 'company_id' in source._fields and source.company_id and source.company_id != company:
            raise AccessError(_('The document belongs to another company.'))
        selected = analyzers or [key for key, label in self._analyzer_selection()]
        if set(selected) - set(dict(self._analyzer_selection())) or not 1 <= limit <= 1000 or quantity <= 0:
            raise UserError(_('Invalid analyzer, quantity or result limit.'))
        engine = self.with_company(company).with_context(allowed_company_ids=[company.id])
        source = source.with_env(engine.env)
        findings = []
        for name in selected:
            if 'state' in source._fields and source.state in ('done', 'cancel') and name != 'flow':
                continue
            findings.extend(getattr(engine, '_analyze_' + name)(source, warehouse, quantity, deadline, limit))
        truncated = len(findings) > limit
        if truncated:
            findings = findings[:limit - 1]
            findings.append(engine._finding('flow', 'result_limit', _('Result limit reached'),
                _('The report is incomplete.'), _('More findings exist than the configured limit.'),
                _('Narrow the scope or increase the result limit.'), source, confidence='undetermined'))
        return findings

    def _reserved_quantity(self, move):
        """Reserved quantity in product stock units using Odoo 19 move units."""
        return move.product_uom._compute_quantity(move.quantity, move.product_id.uom_id, round=False)

    def _bounded(self, model, domain, limit, order='id'):
        if time.monotonic() > self.env.context.get('advisor_deadline', float('inf')):
            raise UserError(_('The execution time budget was reached. Existing alerts are preserved.'))
        records = self.env[model].search(domain, limit=limit + 1, order=order)
        if len(records) > limit:
            raise UserError(_('The analysis exceeds its record budget. Narrow the scope or increase the limit.'))
        records.check_access('read')
        return records

    def _moves(self, source, limit):
        if source._name == 'stock.move':
            moves = source
        elif source._name == 'stock.picking':
            moves = source.move_ids
        elif source._name == 'sale.order':
            moves = source.order_line.move_ids
        elif source._name == 'purchase.order':
            moves = source.order_line.move_ids
        elif source._name == 'mrp.production':
            moves = source.move_raw_ids | source.move_finished_ids
        else:
            moves = self.env['stock.move']
        if len(moves) > limit:
            raise UserError(_('Too many stock moves. Diagnose a smaller document.'))
        moves.check_access('read')
        return moves.filtered(lambda m: m.company_id == self.env.company)

    def _products(self, source, limit):
        if source._name == 'product.product':
            products = source
        elif source._name == 'product.template':
            products = source.product_variant_ids
        elif source._name in ('sale.order', 'purchase.order'):
            products = source.order_line.product_id
        elif source._name == 'mrp.production':
            products = source.product_id | source.move_raw_ids.product_id
        else:
            products = self._moves(source, limit).product_id
        products.check_access('read')
        if len(products) > limit:
            raise UserError(_('Too many variants. Select a specific product variant.'))
        return products.filtered(lambda p: p.type != 'service')

    def _analyze_procurement(self, source, warehouse, quantity, deadline, limit):
        result = []
        moves = self._moves(source, limit).filtered(lambda m: m.state not in ('done', 'cancel'))
        for product in self._products(source, limit):
            demands = moves.filtered(lambda m: m.product_id == product)
            if demands:
                for move in demands:
                    if move.rule_id:
                        rule = move.rule_id
                        result.append(self._finding('procurement', 'stored_rule_%s' % rule.id, rule.display_name,
                            _('The movement explicitly references this stock rule.'),
                            _('The relationship is stored by Odoo. The rule displayed now may have changed since the movement was created.'),
                            _('Inspect its route, source, destination and priorities.'), rule, product, severity='info'))
                    if move.procure_method == 'make_to_stock':
                        result.append(self._stock_policy(product, move.location_id, move, limit))
                    else:
                        result.extend(self._procurement_chain(product, move.location_id,
                            warehouse, move.product_qty, deadline or move.date_deadline or move.date,
                            move, move.route_ids, limit))
            else:
                routes = self.env['stock.route']
                if source._name == 'sale.order':
                    routes = source.order_line.filtered(lambda l: l.product_id == product).route_ids
                result.extend(self._procurement_chain(product, warehouse.lot_stock_id,
                    warehouse, quantity, deadline, source, routes, limit))
        return result

    def _procurement_chain(self, product, location, warehouse, quantity, deadline, source, routes, limit):
        result = []
        seen = set()
        values = {'warehouse_id': warehouse, 'company_id': self.env.company, 'route_ids': routes}
        for depth in range(min(limit, 24)):
            rule = self.env['stock.rule']._get_rule(product, location, values)
            if not rule:
                result.append(self._finding('procurement', 'no_pull_rule', _('No applicable pull rule'),
                    _('No visible pull rule supplies %(product)s into %(location)s.',
                      product=product.display_name, location=location.display_name),
                    _('Rule selection uses explicit, product, category and warehouse routes in Odoo priority order. Push rules require an upstream movement and cannot start this demand.'),
                    _('Review routes and destination locations. This describes the current configuration.'),
                    source, product, quantity, deadline, confidence='inferred'))
                break
            rule.check_access('read')
            if rule.company_id and rule.company_id != self.env.company:
                raise AccessError(_('The selected rule belongs to another company.'))
            if rule.id in seen:
                result.append(self._finding('procurement', 'route_cycle', _('Route cycle detected'),
                    _('A rule repeats in the upstream chain.'), _('The current route chain does not reach a supply action.'),
                    _('Review source and destination locations.'), rule, product, severity='critical'))
                break
            seen.add(rule.id)
            result.append(self._finding('procurement', 'rule_%s' % rule.id, rule.display_name,
                _('%(action)s, %(method)s; route priority %(route)s, rule priority %(rule)s.',
                    action=rule.action, method=rule.procure_method, route=rule.route_sequence, rule=rule.sequence),
                _('This rule is selected by the native Odoo rule lookup for the current configuration.'),
                _('Follow the rule to inspect its route and locations.'), rule, product, severity='info'))
            active_routes = routes | product.route_ids | product.categ_id.total_route_ids | warehouse.route_ids | rule.route_id
            pushes = self._bounded('stock.rule', [
                ('action', 'in', ['push', 'pull_push']),
                ('location_src_id', '=', rule.location_dest_id.id),
                ('route_id', 'in', active_routes.ids),
                '|', ('company_id', '=', False), ('company_id', '=', self.env.company.id),
            ], limit, order='route_sequence, sequence, id')
            for push in pushes:
                result.append(self._finding('procurement', 'push_%s' % push.id, _('Configured push candidate'),
                    _('%(rule)s: %(source)s to %(destination)s, priority %(priority)s.',
                        rule=push.display_name, source=push.location_src_id.display_name,
                        destination=push.location_dest_id.display_name, priority=push.sequence),
                    _('This configured push rule can extend an upstream movement. Its presence does not establish that it was executed for this demand.'),
                    _('Inspect the rule and the explicit stock movement chain.'), push, product,
                    severity='info', confidence='inferred'))
            if rule.action == 'buy':
                result.extend(self._supplier_findings(product, rule, quantity, deadline))
                break
            if rule.action == 'manufacture':
                self.env['mrp.bom'].check_access('read')
                bom = rule._get_matching_bom(product, self.env.company, {})
                if not bom:
                    result.append(self._finding('procurement', 'missing_bom', _('No applicable bill of materials'),
                        _('The manufacture rule has no visible matching normal BOM.'),
                        _('Odoo selects by variant, company, operation type and BOM priority.'),
                        _('Add or review the BOM for this variant and company.'), rule, product))
                else:
                    bom.check_access('read')
                    result.append(self._finding('procurement', 'matching_bom', _('Manufacturing BOM found'),
                        bom.display_name, _('A matching normal BOM exists in the current configuration.'),
                        _('Review component coverage in Shortage Analyzer.'), bom, product, severity='info'))
                break
            if rule.procure_method == 'make_to_stock':
                result.append(self._stock_policy(product, rule.location_src_id, rule, limit))
                break
            if rule.procure_method == 'mts_else_mto':
                result.append(self._finding('procurement', 'hybrid_policy', _('Stock first, procurement if needed'),
                    _('This route uses the hybrid procurement method.'),
                    _('Actual procurement depends on the available stock when Odoo executes the movement.'),
                    _('Inspect the upstream route and stock at execution time.'), rule, product,
                    severity='info', confidence='inferred'))
            if not rule.location_src_id:
                break
            location = rule.location_src_id
        else:
            result.append(self._finding('procurement', 'chain_limit', _('Route depth limit reached'),
                _('The route chain is incomplete.'), _('The analysis stops after 24 rules.'),
                _('Inspect the remaining upstream chain.'), source, product, confidence='undetermined'))
        return result

    def _stock_policy(self, product, location, record, limit):
        points = self._bounded('stock.warehouse.orderpoint', [
            ('product_id', '=', product.id), ('company_id', '=', self.env.company.id),
            ('location_id', '=', location.id)], limit)
        auto = points.filtered(lambda point: point.trigger == 'auto')
        return self._finding('procurement', 'mts_policy', _('Stock-based replenishment'),
            _('%(auto)s automatic and %(manual)s manual reordering rules at the source location.',
                auto=len(auto), manual=len(points - auto)),
            _('The stored make-to-stock method does not itself generate a purchase or manufacturing order. Automatic reordering rules depend on forecasts, thresholds and the scheduler; manual rules require user action.'),
            _('Review Replenishment and the scheduler at the source location.'), record, product, severity='info')

    def _supplier_findings(self, product, rule, quantity, deadline):
        date = max(fields.Date.to_date(deadline or fields.Date.today()), fields.Date.today())
        seller = product._select_seller(quantity=quantity, date=date, uom_id=product.uom_id)
        if seller:
            seller_record = seller
            seller_record.check_access('read')
            seller.partner_id.check_access('read')
            return [self._finding('procurement', 'valid_supplier', _('Matching vendor price found'),
                seller.partner_id.display_name, _('A vendor price matches the current quantity, date, variant and company.'),
                _('Review vendor lead times and the selected procurement rule.'), seller_record, product, severity='info')]
        fallback = rule._get_matching_supplier(product, quantity, product.uom_id, self.env.company, {'date_planned': fields.Date.to_string(date)})
        if fallback:
            return [self._finding('procurement', 'supplier_fallback', _('Vendor fallback may be used'),
                _('No vendor price matches all requested criteria.'),
                _('Odoo 19 progressively relaxes vendor selection constraints for buying. An unmatched minimum quantity or date alone does not prove that purchasing is blocked.'),
                _('Review vendor validity, minimum quantity and procurement context.'), rule, product,
                confidence='inferred')]
        return [self._finding('procurement', 'missing_supplier', _('No vendor available'),
            _('No matching or fallback vendor is visible.'),
            _('The current Buy rule has no vendor candidate. Explicit procurement partners or vendor overrides can change the outcome.'),
            _('Configure a vendor for this variant and company or review the procurement override.'),
            rule, product, confidence='inferred')]

    def _quant_pool(self, product, location, limit, owner=False):
        domain = [('product_id', '=', product.id), ('location_id', 'child_of', location.id),
                  ('company_id', '=', self.env.company.id)]
        if owner:
            domain.append(('owner_id', '=', owner.id))
        quants = self._bounded('stock.quant', domain, limit)
        # Do not call stock.quant._get_available_quantity: Odoo 20 elevates to sudo.
        pools = defaultdict(float)
        for quant in quants:
            pools[quant.lot_id.id] += quant.quantity - quant.reserved_quantity
        free = sum(max(0, amount) for amount in pools.values()) if product.tracking in ('lot', 'serial') else max(0, sum(pools.values()))
        return free, quants

    def _coverage(self, product, location, quantity, deadline, limit, move=False, pools=None):
        owner = move.restrict_partner_id if move else self.env['res.partner']
        key = (product.id, location.id)
        cached = pools.get(key) if pools is not None else None
        if cached is not None:
            if move and move.id in cached['allocations']:
                return cached['allocations'][move.id]
            return self._allocate_hypothetical(cached, quantity, deadline, owner.id)
        free, quants = self._quant_pool(product, location, limit)
        owned = self._reserved_quantity(move) if move else 0
        needed = max(0, quantity - owned)
        location_ids = self._bounded('stock.location', [('id', 'child_of', location.id)], limit).ids
        common = [('company_id', '=', self.env.company.id), ('product_id', '=', product.id),
                  ('state', 'not in', ['done', 'cancel', 'draft'])]
        demands = self._bounded('stock.move', common + [('location_id', 'in', location_ids),
            ('location_dest_id', 'not in', location_ids)], limit, order='date, id')
        incoming = self._bounded('stock.move', common + [('location_dest_id', 'in', location_ids),
            ('location_id', 'not in', location_ids)], limit, order='date, id')
        supplies = [{'move': supply, 'left': supply.product_qty} for supply in incoming]
        lot_owner_stock = defaultdict(float)
        for quant in quants:
            lot_owner_stock[(quant.owner_id.id, quant.lot_id.id)] += quant.quantity - quant.reserved_quantity
        free_by_owner = defaultdict(float)
        for (owner_id, lot_id), amount in lot_owner_stock.items():
            free_by_owner[owner_id] += max(0, amount)
        pool = {'free_by_owner': free_by_owner, 'supplies': supplies, 'allocations': {}}
        allocations = pool['allocations']
        # Forecast allocation is explicit inference. Existing reservations are preserved.
        for demand in demands:
            residual = max(0, demand.product_qty - self._reserved_quantity(demand))
            stock = self._consume_free(pool, residual, demand.restrict_partner_id.id)
            residual -= stock
            due = deadline if move and demand == move and deadline else demand.date_deadline or demand.date
            on_time = 0
            late = 0
            dates = []
            for supply in supplies:
                supply_move = supply['move']
                linked = supply_move.move_dest_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
                if linked and demand not in linked:
                    continue
                if demand.restrict_partner_id and supply_move.restrict_partner_id != demand.restrict_partner_id:
                    continue
                allocated = min(residual, supply['left'])
                if allocated <= 0:
                    continue
                supply['left'] -= allocated
                residual -= allocated
                dates.append(supply_move.date)
                if due and supply_move.date > fields.Datetime.to_datetime(due):
                    late += allocated
                else:
                    on_time += allocated
            allocations[demand.id] = (stock, on_time, late, residual, max(dates) if dates else False)
        if pools is not None:
            pools[key] = pool
        if move and move.id in allocations:
            return allocations[move.id]
        return self._allocate_hypothetical(pool, needed, deadline, owner.id)

    def _consume_free(self, pool, needed, owner_id=False):
        remaining = needed
        for candidate in sorted(pool['free_by_owner']):
            if owner_id and candidate != owner_id:
                continue
            take = min(remaining, pool['free_by_owner'][candidate])
            pool['free_by_owner'][candidate] -= take
            remaining -= take
        return needed - remaining

    def _allocate_hypothetical(self, pool, needed, deadline, owner_id=False):
        stock = self._consume_free(pool, needed, owner_id)
        needed -= stock
        on_time = late = 0
        dates = []
        for supply in pool['supplies']:
            supply_move = supply['move']
            if supply_move.move_dest_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
                continue
            if owner_id and supply_move.restrict_partner_id.id != owner_id:
                continue
            allocated = min(needed, supply['left'])
            supply['left'] -= allocated
            needed -= allocated
            if allocated > 0:
                dates.append(supply_move.date)
                if deadline and supply_move.date > fields.Datetime.to_datetime(deadline):
                    late += allocated
                else:
                    on_time += allocated
        return stock, on_time, late, needed, max(dates) if dates else False

    def _requirements(self, source, warehouse, quantity, deadline, limit):
        if source._name in ('product.product', 'product.template'):
            return [(p, quantity, warehouse.lot_stock_id, deadline, False) for p in self._products(source, limit)]
        if source._name == 'sale.order':
            rows = []
            for line in source.order_line.filtered(lambda l: l.product_id.type != 'service' and not l.display_type):
                moves = line.move_ids.filtered(lambda m: m.state not in ('done', 'cancel') and m.location_dest_id.usage == 'customer')
                due = deadline or source.commitment_date or source.expected_date
                if moves:
                    rows.extend((m.product_id, m.product_qty, m.location_id, due, m) for m in moves)
                elif source.state in ('draft', 'sent'):
                    rows.append((line.product_id, line.product_uom_id._compute_quantity(
                        max(0, line.product_uom_qty - line.qty_delivered), line.product_id.uom_id),
                        warehouse.lot_stock_id, due, False))
            return rows
        moves = self._moves(source, limit).filtered(lambda m: m.state not in ('done', 'cancel'))
        if source._name == 'mrp.production':
            moves &= source.move_raw_ids
        return [(m.product_id, m.product_qty, m.location_id, deadline or m.date_deadline or m.date, m)
                for m in moves if m.location_id.usage == 'internal']

    def _analyze_shortage(self, source, warehouse, quantity, deadline, limit):
        requirements = self._requirements(source, warehouse, quantity, deadline, limit)
        result = []
        # Merge hypothetical shared components; real stock moves remain distinct demands.
        pending = list(requirements)
        hypothetical = defaultdict(float)
        for product, qty, location, due, move in pending:
            if not move:
                hypothetical[(product.id, location.id, due)] += qty
        pending = [row for row in pending if row[4]] + [
            (self.env['product.product'].browse(p), qty, self.env['stock.location'].browse(l), d, False)
            for (p, l, d), qty in hypothetical.items()]
        expanded = 0
        component_needs = defaultdict(float)
        coverage_pools = {}
        def analyze(product, qty, location, due, move, path=()):
            nonlocal expanded
            expanded += 1
            if expanded > limit or len(path) >= 12:
                raise UserError(_('BOM analysis exceeds its record or depth budget.'))
            if product.id in path:
                raise UserError(_('A cyclic BOM was encountered. Review its component structure.'))
            stock, on_time, late, missing, arrival = self._coverage(product, location, qty, due, limit, move, coverage_pools)
            reference = move or source
            code = 'uncovered' if product.uom_id.compare(missing, 0) > 0 else 'late_supply' if product.uom_id.compare(late, 0) > 0 else 'pending_supply' if on_time > 0 else 'covered'
            titles = {'uncovered': _('Uncovered demand'), 'late_supply': _('Supply arrives after the required date'),
                      'pending_supply': _('Covered by pending supply'), 'covered': _('Covered by available or reserved stock')}
            result.append(self._finding('shortage', code, titles[code],
                _('%(product)s: demand %(qty).3f %(unit)s; free allocated %(stock).3f, reserved %(reserved).3f, pending on time %(ontime).3f, late %(late).3f, uncovered %(missing).3f.',
                    product=product.display_name, qty=qty, unit=product.uom_id.display_name, stock=stock,
                    reserved=self._reserved_quantity(move) if move else 0, ontime=on_time, late=late, missing=missing),
                _('Visible confirmed competing demands consume the common supply pool once, in scheduled-date order. Existing reservations are protected. Pending dates are forecasts and allocation is inferred, not a reservation.'),
                _('Review the forecast, incoming documents and component requirements.'), reference, product,
                missing + late, due, severity='critical' if code == 'uncovered' else 'warning' if code == 'late_supply' else 'info',
                confidence='inferred', evidence=_('Source location: %(location)s. Latest allocated incoming date: %(date)s.',
                    location=location.display_name, date=format_datetime(self.env, arrival) if arrival else _('None'))))
            if product.uom_id.compare(missing, 0) <= 0:
                return
            self.env['mrp.bom'].check_access('read')
            bom = self.env['mrp.bom']._bom_find(product, company_id=self.env.company.id)[product]
            if not bom:
                return
            bom.check_access('read')
            factor = product.uom_id._compute_quantity(missing, bom.product_uom_id, round=False) / bom.product_qty
            for line in bom.bom_line_ids:
                line.check_access('read')
                if line._skip_bom_line(product):
                    continue
                amount = line.product_uom_id._compute_quantity(line.product_qty * factor, line.product_id.uom_id, round=False)
                component_needs[(line.product_id.id, location.id, due, path + (product.id,))] += amount
        for row in pending:
            analyze(*row)
        # Breadth-first aggregation prevents duplicate use for shared BOM components.
        while component_needs:
            layer = component_needs
            component_needs = defaultdict(float)
            merged = {}
            for (pid, lid, due, path), qty in layer.items():
                key = (pid, lid, due)
                existing = merged.get(key, (0, ()))
                merged[key] = (existing[0] + qty, tuple(set(existing[1]) | set(path)))
            for (pid, lid, due), (qty, path) in merged.items():
                analyze(self.env['product.product'].browse(pid), qty,
                        self.env['stock.location'].browse(lid), due, False, path)
        return result

    def _analyze_reservation(self, source, warehouse, quantity, deadline, limit):
        result = []
        for move in self._moves(source, limit).filtered(lambda m: m.state not in ('done', 'cancel')):
            policy = move.picking_type_id.reservation_method
            due = move.reservation_date
            if move._should_bypass_reservation():
                code, title, severity = 'bypass', _('Reservation is not required'), 'info'
            elif move.state == 'draft':
                code, title, severity = 'draft', _('Draft movement'), 'info'
            elif move.state == 'assigned':
                code, title, severity = 'reserved', _('Movement is reserved'), 'info'
            elif policy == 'manual':
                code, title, severity = 'manual', _('Manual reservation policy'), 'info'
            elif policy == 'by_date' and due and due > fields.Date.today():
                code, title, severity = 'not_due', _('Reservation date has not arrived'), 'info'
            elif move.state == 'waiting':
                code, title, severity = 'waiting', _('Waiting for an upstream operation'), 'info'
            else:
                code, title, severity = 'incomplete', _('Reservation is incomplete'), 'warning'
            free, quants = self._quant_pool(move.product_id, move.location_id, limit, move.restrict_partner_id)
            result.append(self._finding('reservation', code, title,
                _('Demand %(qty).3f; reserved/prepared %(reserved).3f; visible free eligible stock %(free).3f %(unit)s. Policy %(policy)s; reserve date %(date)s.',
                    qty=move.product_qty, reserved=self._reserved_quantity(move), free=free,
                    unit=move.product_id.uom_id.display_name, policy=policy or _('Not applicable'), date=due or _('None')),
                _('Availability is scoped to the source location subtree, company and required owner. Lot, package and removal constraints can further restrict actual reservation; positive free stock alone does not prove an Odoo error.'),
                _('Inspect Detailed Operations, lots, packages, ownership and competing reservations before considering Check Availability.'),
                move, move.product_id, max(0, move.product_qty - self._reserved_quantity(move)),
                deadline or move.date_deadline, severity=severity,
                confidence='inferred' if code == 'incomplete' else 'confirmed',
                evidence=_('Location %(location)s. Visible stock %(total).3f, reserved by all operations %(reserved).3f. Lots %(lots)s; packages %(packages)s; owners %(owners)s.',
                    location=move.location_id.display_name, total=sum(quants.mapped('quantity')),
                    reserved=sum(quants.mapped('reserved_quantity')), lots=len(quants.lot_id),
                    packages=len(quants.package_id), owners=len(quants.owner_id))))
        return result

    def _analyze_flow(self, source, warehouse, quantity, deadline, limit):
        queue = list(self._moves(source, limit))
        seen = set()
        result = []
        for move in queue:
            if move.id in seen:
                continue
            if len(seen) >= limit:
                raise UserError(_('The document flow exceeds its record budget.'))
            move.check_access('read')
            if move.company_id != self.env.company:
                continue
            seen.add(move.id)
            related = [('move_orig_ids', move.move_orig_ids), ('move_dest_ids', move.move_dest_ids)]
            for field in ('picking_id', 'purchase_line_id', 'production_id', 'raw_material_production_id', 'sale_line_id'):
                if field in move._fields and move[field]:
                    record = move[field]
                    record.check_access('read')
                    if field in ('purchase_line_id', 'sale_line_id'):
                        record = record.order_id
                        record.check_access('read')
                    result.append(self._finding('flow', '%s_%s_%s' % (move.id, field, record.id),
                        record.display_name, _('Explicit %(relation)s relationship from %(move)s.', relation=field, move=move.display_name),
                        _('This link is stored by Odoo. It does not imply that the document serves a single demand.'),
                        _('Open the document and follow its linked operations.'), record, move.product_id, severity='info'))
            for field, targets in related:
                targets.check_access('read')
                for target in targets:
                    if target.company_id != self.env.company:
                        continue
                    result.append(self._finding('flow', '%s_%s_%s' % (move.id, field, target.id),
                        target.display_name, _('Explicit %(relation)s link from %(move)s.', relation=field, move=move.display_name),
                        _('A supply movement can have several downstream demands. Quantities are not assigned one-to-one by this link.'),
                        _('Inspect all linked demands before allocating supply.'), target, target.product_id, severity='info'))
                queue.extend(targets)
        if not result:
            result.append(self._finding('flow', 'no_explicit_flow', _('No explicit document chain found'),
                _('No accessible stock document relationship is available for this source.'),
                _('Draft documents may not yet have stock moves. Matching origin text is not treated as an explicit relationship.'),
                _('Confirm the relevant business document when appropriate and diagnose its stock moves.'), source,
                severity='info', confidence='undetermined'))
        return result

    def _analyze_risk(self, source, warehouse, quantity, deadline, limit):
        if source._name != 'sale.order':
            return []
        due = deadline or source.commitment_date
        if not due:
            return [self._finding('risk', 'no_commitment', _('No committed delivery date'),
                _('The sales order has no committed date.'), _('Delivery risk cannot be compared against a customer commitment.'),
                _('Agree a delivery date or supply an analysis deadline.'), source, severity='info', confidence='undetermined')]
        shortages = self._analyze_shortage(source, warehouse, quantity, due, limit)
        risks = []
        for finding in shortages:
            if finding['severity'] == 'info':
                continue
            finding = dict(finding, analyzer='risk', code='delivery_' + finding['code'],
                title=_('Delivery commitment at risk'), relevant_date=due)
            risks.append(finding)
        queue = list(self._moves(source, limit))
        seen = set()
        for move in queue:
            if move.id in seen or move.state in ('done', 'cancel'):
                continue
            if len(seen) >= limit:
                raise UserError(_('The delivery risk chain exceeds its record budget.'))
            move.check_access('read')
            if move.company_id != self.env.company:
                continue
            seen.add(move.id)
            queue.extend(move.move_orig_ids)
            if move.production_id:
                move.production_id.check_access('read')
                queue.extend(move.production_id.move_raw_ids)
            if move.raw_material_production_id:
                for finding in self._analyze_shortage(move, warehouse, quantity, due, limit):
                    if finding['severity'] != 'info':
                        risks.append(dict(finding, analyzer='risk', code='upstream_' + finding['code'],
                            title=_('Manufacturing component puts delivery at risk')))
            coverage = None
            if move.location_id.usage == 'internal':
                coverage = self._coverage(move.product_id, move.location_id, move.product_qty, due, limit, move)
            future_covered = coverage and coverage[2] == 0 and coverage[3] == 0 and fields.Datetime.to_datetime(due) > fields.Datetime.now()
            for finding in self._analyze_reservation(move, warehouse, quantity, due, limit):
                if finding['severity'] != 'info' and not future_covered:
                    risks.append(dict(finding, analyzer='risk', code='reservation_' + finding['code'],
                        title=_('Incomplete reservation needs review')))
            if move.date > fields.Datetime.to_datetime(due):
                risks.append(self._finding('risk', 'operation_late_%s' % move.id, _('Operation scheduled after commitment'),
                    _('Operation date %(operation)s; committed date %(commitment)s.', operation=format_datetime(self.env, move.date), commitment=format_datetime(self.env, due)),
                    _('The stored scheduled date falls after the commitment. It is an estimate, not a guaranteed completion date.'),
                    _('Review the purchase, manufacturing or transfer chain and communicate the risk.'), move,
                    move.product_id, move.product_qty, due, confidence='inferred'))
        if not risks:
            risks.append(self._finding('risk', 'no_visible_risk', _('No risk detected in the visible scope'),
                _('No uncovered or late supply was detected for the commitment.'),
                _('This local stock forecast does not model finite manufacturing capacity, transport execution or supplier reliability.'),
                _('Continue monitoring actual execution.'), source, date=due, severity='info', confidence='inferred'))
        return risks
