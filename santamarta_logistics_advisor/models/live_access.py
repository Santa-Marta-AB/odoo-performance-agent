"""Odoo 19 live evidence restrictions, applied to searches and direct access."""
from functools import partial
from odoo import api, models
from odoo.fields import Domain


class LogisticsLiveAccess(models.AbstractModel):
    _name = 'sm.logistics.live.access'
    _description = 'Live logistics evidence access'

    @api.model
    def _logistics_access_domain(self):
        return Domain.TRUE

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, *, active_test=True, bypass_access=False):
        if not self.env.su and not bypass_access:
            domain = Domain(domain) & self._logistics_access_domain()
        return super()._search(domain, offset=offset, limit=limit, order=order,
            active_test=active_test, bypass_access=bypass_access)

    def _check_access(self, operation):
        denied = super()._check_access(operation)
        if denied or self.env.su or operation == 'create' or not self:
            return denied
        # Linked-model queries retain viewer permissions before membership testing.
        domain = self._logistics_access_domain()
        allowed = self.sudo().with_context(active_test=False).filtered_domain(domain)
        forbidden = self - allowed
        if forbidden:
            return forbidden, partial(self.env['ir.rule']._make_access_error, operation, forbidden)
        return None
