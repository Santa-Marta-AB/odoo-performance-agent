# Odoo 19 technical adaptation

The Free and Professional editions retain the same functional scope as Odoo 20:
five manual analyzers, bounded automatic checks, shared exceptions, reversible
Kanban, history, dashboard charts and explicit sales-demand escalation links.

| Area | Odoo 19 implementation |
| --- | --- |
| Security | Native ir.model.access grants and global ir.rule company/owner domains |
| Live evidence permissions | Shared abstract mixin extends _search and _check_access for reports, findings, exceptions and events |
| SQL membership | Native Query.select with SQL.identifier for the query table's id |
| Stock move units | product_uom; reserved quantity converted from quantity to the product stock unit |
| Manufacturing and BOM units | product_uom_id |
| Vendor selection | _select_seller returns a supplierinfo record; _get_matching_supplier provides native fallback |
| Product tracking | Explicit lot/serial comparison; quantity-only tracking is the string none |
| Owl state | useState |
| Charts | Native web.chartjs_lib bundle, fixed useRef canvases and useEffect creation/destruction |
| Icons | Odoo 19 FontAwesome classes |

Searches and aggregations retain the viewer's live document permissions. Direct
reads and writes enforce the same evidence domain. Temporary reports and their
findings have explicit creator restrictions. The two additional Odoo 19 security
regressions exercise direct reads, writes, searches, counts and grouped queries
after evidence revocation, and isolation between report creators.

Sales-demand tracing uses the stored downstream move chain, manufacturing
outputs, sale lines and native stock.reference links available in both versions.
It does not infer demand from a matching SKU or Origin text, and does not imply
per-order allocation when a supply/reference is shared.

The local environment is Odoo 19 Community. Enterprise testing remains pending.
Python addons require Odoo.sh or self-hosting; Odoo Online SaaS is excluded.
Professional remains EUR 149 with OPL-1. The Free dependency remains LGPL-3.
