# Verification report

Verification date is 26 December 2026. Target is the existing Odoo 20 Community
source checkout and development environment. The released addon version in this
local package is `20.0.1.0.2` for Free and `20.0.1.3.2` for Professional.

## Functional verification

The final automated run completed **68 functional tests with zero failures and
zero errors** in **9.82 seconds**, using 8,051 database queries including fixture
creation. These timings describe this synthetic suite on this development host.
They are not a production-volume benchmark.

The tests cover missing pull routes, absent suppliers, native vendor fallback,
absent manufacturing BOMs, MTO lookup at the existing movement's source location,
MTS behavior and automatic/manual reordering policies. Shortage coverage includes
pending supply on time and late, protected existing reservations, shared incoming
supply, explicitly earmarked supply, different warehouses, multilevel BOMs,
components shared at different depths, variant-specific BOMs and unit conversion.
An actual draft manufacturing order is checked against its raw-material moves.

Reservation cases include manual policy, a future reservation date, inventory
reserved for another order, stock tracked by lot and an owner restriction.
Document-flow tests verify that shared stored links remain shared and draft
orders do not receive invented relationships. Delivery tests distinguish missing
commitments, on-time pending coverage and late receipts.

Security tests cover company isolation, denied source access, caller recordsets
created under higher privileges, collaboration in the shared company inbox,
private monitor configuration and revocation of evidence permissions after an
alert has been stored. Historical evidence also disappears from searches when
its source is no longer readable.

Monitoring tests cover incidence idempotence, acknowledgements, follow-up,
automatic resolution, reopening, database-enforced uniqueness, severity
thresholds, bounded batches, terminal-document rechecks and execution history.
Failed and truncated checks explicitly preserve alerts. Notifications are
suppressed in the test runner and in the laboratory context.

A 100-demand functional scenario checks that only 50 units of pending supply are
allocated across those demands, with fewer than 600 diagnosis queries. The test
checks the common ledger behavior rather than asserting browser performance.

The read-only test replaces create/write/unlink on eight logistics models with
operations that fail the test. All five analyzers complete without invoking them.

The detailed final test log is `logs/logistics-demand-tests.log` in the development
workspace. Injected failure tests deliberately log their synthetic errors; the
Odoo test-runner result at the end is authoritative.

## Lifecycle verification

`tools/logistics_advisor_lab/verify-lifecycle.py` operates only on the disposable
`sm_logistics_verify` database. It successfully uninstalls both addons, installs
Free alone while Professional remains uninstalled, reinstalls Professional and
upgrades both addons.

Before and after those operations it compares every row, including identifiers
and timestamps, in eleven business tables. Sales, purchase, move, move-line,
transfer, quant, rule, manufacturing-order and BOM rows remain identical. The
fixture includes three sales orders, two purchase orders, ten stock moves, two
move lines and ten transfers. This confirms lifecycle behavior on this dataset.

The structured result is `.work/logistics-lifecycle-result.json` in the workspace.
The lifecycle script never deletes or resets business fixtures.

## Authenticated visual verification

The disposable database `sm_logistics_preview` contains explicitly
synthetic sales, purchases and stock operations created through native order
confirmation. Native exception, diagnosis and evidence screens were verified
there with an authenticated administrator session. The redesigned visual
dashboard was verified directly in Odoo-dev with `admin-clon`, using the
labelled development scenarios and existing demo documents.

- Visual exception dashboard with six KPIs, analyzer breakdown, follow-up chart,
  recorded history, recent activity and priorities.
- Exception kanban cards.
- Manual diagnosis with evidence links.
- An exception's detailed observation, explanation and evidence.

The dashboard browser check also compares its six indicators against the API,
opens a critical-exception list and an individual diagnosis, changes warehouse
and history filters, and checks a 420-pixel viewport. API regression tests cover
warehouse scope, denied access and evidence-permission revocation.

The browser check reports zero runtime exceptions and zero missing-widget
warnings. Real screenshots are stored in the addons' `static/description`
directories. The data in those images is synthetic and is not customer data.
The temporary browser and preview server are closed after verification.

The original lab UI runner is `tools/logistics_advisor_lab/run-ui.py`. The new
dashboard assertions are in `verify-dashboard.mjs`, accepting credentials via
standard input. Its structured result is `.work/logistics-dashboard-ui-result.json`.
The seed script requires a fresh disposable preview database and writes temporary
owner-readable laboratory credentials, which are excluded from the distribution.

## Development activation

Both addons are installed in `odoo_all_clean`, served by the existing Odoo 20
development runtime. Internal labelled test products remain available; the old demo menu has been removed.
Two initial monitors cover delivery commitments and material coverage for the
main development company and warehouse. Notifications are disabled. The bounded
scheduled action is active and respects each monitor's own interval.

A diagnostic executed as the normal administrator without elevated privileges
completed successfully. A second check authenticated as the existing `admin-clon`
account over HTTPS through the local Nginx virtual host, with hostname and
certificate verification. It completed a manual diagnosis and loaded graph,
pivot and kanban metadata and the dashboard's grouped alert query.

The direct connection to the public IP of `odoo-dev.santamarta.se` is refused
from this host. Local Nginx is running and serves the virtual host successfully.
Public-network reachability therefore remains unverified. No proxy or DNS
configuration was changed for this product.

A database backup made before installation is stored at
`backups/before-logistics-advisor-20261224-1715.dump`. The runtime uses the
pre-existing transient systemd service arrangement and was restored and restarted
after installation.

## Limits and publication decisions

- Enterprise has not been installed or tested. Compatibility remains a design
  target. Odoo 19 is outside this initial package's implementation scope.
- Allocation of unreserved stock and pending supply is an inferred forecast.
  Finite capacity, vendor reliability, transport execution and APS scheduling are
  outside its scope.
- Detailed lot/package eligibility, expiration addons, overlapping source
  location subtrees, specialized removal strategies and customer-specific
  logistics rules need review in standard Forecast and Detailed Operations.
  The analyzer exposes location, owner, lot and package evidence and does not
  certify the full detailed reservation decision.
- Procurement conclusions describe current data. They cannot establish a past
  cause from a route or vendor configuration that may have changed. Reordering
  rules are summarized at the exact source location; broader warehouse policies
  should also be checked in Replenishment.
- Deleted or newly inaccessible source/evidence records hide the corresponding
  stored alerts. They do not produce a claimed successful resolution.
- Record, BOM depth and cooperative time limits can yield an explicitly incomplete
  check. An individual SQL query is not interrupted by the cooperative timer.
- Notification dispatch has intentionally not been exercised against an email
  recipient. Product notification creation is suppressed throughout the tests
  and preview runs. The preview setup recorded one native Odoo password-change
  security notice in exception state, with no recipient and no outgoing mail
  server. It was not delivered. The seed fixture now suppresses that native
  notice during its isolated password setup.
- Load testing against a production-sized dataset remains outside this synthetic
  verification. Begin with the conservative development batch sizes.
- Free is LGPL-3 with price zero. Professional is OPL-1, priced at EUR 149
  for the selected Odoo major version. The service scope is documented in its
  SUPPORT.md and its store description.
- The existing Santa Marta addon icon is reused. It can be replaced during the
  commercial design review.

The package, manuals, translation templates, screenshots and Odoo Apps HTML are
prepared locally. Store publication has been authorized by the owner. Remote publication status
is recorded separately in the release instructions. Production deployment is
not part of this publication task.

## Reversible Kanban verification

Four additional regression cases exercise the `web_save` entry point used by
Kanban, forward/backward moves, manual resolution and reopening, mixed batches,
repeated saves, resolution dates, per-transition actor/state snapshots, atomic
permission checks and subsequent monitor reconciliation. Dashboard history also
counts a return from Resolved as a reopening for any target open state.

The isolated browser test drags a real card through Following up, Acknowledged,
New, Resolved, Acknowledged and New using mouse events. After each drop it reads
the stored state and resolution date through the authenticated session. It
verifies six additional history entries and returns the fixture to New.

The updated board is also inspected as `admin-clon` in Odoo-dev. All four columns,
including empty columns, render with draggable cards. The shared company/evidence
permissions continue to apply. Browser results are saved in
`.work/logistics-kanban-drag-result.json` and
`.work/logistics-kanban-inspect-result.json` in the workspace.

## Sales demand trace verification

Eleven regression tests cover a missing manufacturing component linked through
its finished movement to the demanding sales order, exclusion of an unrelated
order selling that component, multi-order supply, sales-source scoping, shared
procurement references, revoked order permissions, company isolation, current
and archived assignees, unassigned orders, traversal limits and read-only access
to the underlying business models. Product matching and Origin text alone do
not create sales links.

Authenticated Odoo-dev browser verification as `admin-clon` confirms that alert
25 exposes order S00072, customer [SM-LA DEMO] Baltic Assembly and salesperson
Mitchell Admin. Its smart button opens the native sales-order form. The exception
Kanban and dashboard priority table display commercial context, and dashboard
order links open their native forms. Browser checks report no runtime errors.
The complete dashboard check also passes KPI/RPC reconciliation, filtered drill
downs, warehouse/history controls and a 420-pixel viewport layout. Results are in
`.work/logistics-demand-ui-result.json` and
`.work/logistics-dashboard-ui-result.json`. Professional 20.0.1.3.2 is active in
`odoo_all_clean`; existing alerts need no monitor rerun to display the trace.

## Publication metadata revision

Free 20.0.1.0.2 and Pro 20.0.1.3.2 add final store metadata, the agreed support
scope and Professional's OPL-1 license and EUR 149 price. The diagnostic and
monitoring code is identical to the 64-test verified revision described above.
No Enterprise test or performance certification is implied by these metadata.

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
show the actual menu. Results are in .work/logistics-no-demo20-dashboard-ui-result.json,
.work/logistics-no-demo20-demand-ui-result.json and .work/logistics-no-demo20-diagnosis-ui-result.json.
