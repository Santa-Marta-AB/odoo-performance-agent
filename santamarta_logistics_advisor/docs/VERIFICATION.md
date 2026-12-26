# Odoo 19 verification report

Verification date: 26 December 2026. Target: the local Odoo 19 Community checkout.
Free version: 19.0.1.0.2, LGPL-3, EUR 0. Professional version: 19.0.1.3.2,
OPL-1, EUR 149 as a one-off purchase for the selected Odoo major version.
Enterprise validation remains pending.

## Automated functional and security checks

The final suite completed **70 tests, zero failures and zero errors**, in
**10.14 seconds**, using 10,317 queries including fixture setup. These are
synthetic-suite timings on the development host, not a production benchmark.
The detailed result is in odoo19/logs/logistics-final-tests.log.

The 64 functional regressions carried over from Odoo 20 pass against native
Odoo 19 records and APIs. Coverage includes five analyzers, competing/shared
supply, on-time and late receipts, reservations, owners/lots, routes, vendor
fallback, BOMs/variants, multilevel shared components, UoM conversion, source
permissions, company isolation, bounded monitoring, idempotent incidences,
manual and automatic state transitions, history, dashboard scope, sales-demand
tracing, shared references, current/archived salespeople and read-only diagnosis.

Two Odoo 19-specific regressions verify that cached reports and findings remain
private to the report creator, and that evidence revocation blocks direct reads,
write access checks, searches, counts and grouped queries. Standard ACLs and
record rules are combined with live evidence restrictions in _search() and
_check_access(). Business-model queries retain the viewer's permissions.

Tests deliberately inject failures and a duplicate incidence to verify error
handling. Those expected log entries are not test failures. Test notifications
are suppressed; no external email dispatch is exercised.

## Authenticated browser verification

The installed Odoo19-dev instance was checked with an authenticated admin session.
All of the following passed with no browser runtime errors:

- Six dashboard indicators reconciled with authenticated API results.
- Both real Chart.js instances rendered: follow-up doughnut and history line.
- Five analyzer rows, filtered drill-downs, warehouse and history controls.
- Responsive layout at a 420-pixel viewport, without page-wide horizontal overflow.
- Exception form, native sales-order navigation and dashboard order links.
- Four draggable Kanban columns, including empty states.
- Manual Free diagnosis with 13 findings and a real Odoo 19 screenshot.

A manufacturing-component alert traces through LADE/MO/00001 to sales order
S00032, customer [SM-LA DEMO] Baltic Assembly and salesperson Mitchell Admin.
The unrelated direct sale of the component is not substituted for that demand.
Shared supply can expose several orders without implying per-order allocation.

A separate browser on the isolated verification database performed six mouse
moves: New to Following up, Acknowledged, New, Resolved, Acknowledged and New.
Each saved state, resolution timestamp and history increment was checked over
the authenticated API. The fixture returned to New.

Screenshots in both addons' static/description directories were captured from
Odoo 19. They contain clearly labelled synthetic scenarios. Browser result files
are .work/logistics19-dashboard-ui-result.json,
.work/logistics19-demand-ui-result.json,
.work/logistics19-diagnosis-ui-result.json and
.work/logistics19-kanban-drag-result.json in the development workspace.

## Lifecycle and business-data preservation

On the isolated odoo19_sm_logistics_verify database, both addons were uninstalled,
Free was installed alone while Pro remained uninstalled, Pro was reinstalled,
and both were upgraded. Every step passed.

Full-row hashes, including identifiers and timestamps, were compared before and
after for eleven business tables. All remained identical. The persistent sample
contained one sales order/line, one purchase order/line, three stock moves, one
move line, two transfers, seven stock rules and one manufacturing order. Quant
and BOM tables were also compared; they were empty in this lifecycle fixture.
Functional tests separately cover populated quant and BOM scenarios.

The lifecycle result is .work/logistics19-lifecycle-result.json. Only our two
addons were uninstalled; no business fixture was deleted or reset.

## Development activation

Both editions are installed in odoo19_demo, served by odoo19-dev.service on
127.0.0.1:8079. HTTPS access through the local Nginx hostname route returned 200.
A dedicated [SM-LA DEMO] warehouse holds five sales orders, two purchase orders,
one manufacturing order and five bounded monitors. Initial checks produced 26
exceptions, including 10 critical findings. A repeated run retained the same
incidence IDs. The existing admin clone can see the shared company inbox.

Email/activity notifications are disabled on these monitors. The bounded cron
was explicitly enabled in development. Distributed installations still start
with the scheduler inactive and notifications disabled.

## Product limits and publication

Diagnostics are advisory, read-only interpretations of visible Odoo data.
Special reservation rules, removal strategies, detailed lot/package eligibility,
third-party extensions and production-scale loads need customer-environment
validation. Record/depth/time budgets can produce partial results. A cooperative
time budget cannot interrupt an individual SQL query. Missing access does not
establish successful resolution of an existing exception.

Enterprise source and runtime were not available for testing. Python addons
require Odoo.sh or self-hosted Odoo; Odoo Online SaaS is excluded. No production
deployment, external email delivery or Enterprise certification is claimed.

The owner has authorized GitHub publication. Free belongs on branch 19.0 of the
existing public repository; Professional belongs on branch 19.0 of the separate
private repository. The owner performs the Odoo Apps scan. Remote commit IDs and
publication status are recorded separately in the release result.

## Demo navigation removal

The new Free package has no demo manifest entry or demo XML. Customer navigation
uses Diagnose with existing products and documents. Native post-upgrade scripts
in both Free and Pro remove the legacy module-owned menu. They remove its action
only when no customer menu reuses it. Products are never deleted or archived by
this cleanup; an unrelated menu with the same label is unaffected.

The actual upgrade was exercised with noupdate legacy records in a disposable
database. Both migration runners executed. Thirteen business tables, including
products and product templates, retained identical row hashes. Four additional
regressions cover Free and Pro, safe deletion, idempotence and customer action
reuse. Development screenshots are refreshed after activating the cleanup.

Authenticated development verification after activation confirms that Demo diagnosis
is absent, Diagnose remains available and normal workflows pass without browser
runtime errors. Updated evidence, diagnosis, exceptions and dashboard screenshots
show the actual menu. Results are in .work/logistics-no-demo19-dashboard-ui-result.json,
.work/logistics-no-demo19-demand-ui-result.json and .work/logistics-no-demo19-diagnosis-ui-result.json.
