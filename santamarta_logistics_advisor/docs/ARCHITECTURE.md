# Architecture and diagnostic scope

## Packaging

`Logistics Advisor` is the independently installable Free core. It depends only
on standard Odoo modules. `Logistics Advisor Professional` depends on that core
and Odoo Mail. No core modification, monkeypatch of production behavior, network
service, generative model or browser-side business-rule implementation is used.
The Free addon uses LGPL-3. Professional uses OPL-1 and costs EUR 149 as a
one-off purchase for the selected Odoo major version. Its LGPL-3 dependency
retains its own license. The agreed service scope is in Professional SUPPORT.md.

## Core

`sm.logistics.engine` is an abstract ORM service. `diagnose()` accepts one supported
record, an allowed company, warehouse, analyzer list, quantity, optional deadline
and a bounded result budget. It rebinds incoming recordsets to the caller's
permissions before checking access, then limits the environment to the selected
company. It returns dictionaries of findings rather than modifying logistics data.

`sm.logistics.diagnosis` and `sm.logistics.diagnosis.line` are temporary reports.
Every finding includes type, stable code, title, observed state, explanation,
evidence, advice, severity, confidence, product, affected quantity, relevant date
and evidence reference. Reference navigation checks current access again.

For existing MTO movements, upstream procurement starts at the source location,
as in the native stock-move confirmation code. Stored MTS movements are explained
through their policy and source-location reordering rules. Analyses use standard
`stock.rule._get_rule()`, the native supplier fallback,
`stock.rule._get_matching_bom()`, `mrp.bom._bom_find()`, BOM-line variant filtering,
unit conversion and reservation policies. Readonly access is enforced on returned
records. Availability is derived from visible quants through the ORM because the
standard stock availability method elevates privileges internally.

An extension addon can inherit `sm.logistics.engine`, extend
`_analyzer_selection()` with its identifier and translated label, and implement
`_analyze_IDENTIFIER(source, warehouse, quantity, deadline, limit)`. It returns
findings through `_finding()`. Analyzer selections in the wizard, findings,
monitors and alerts obtain their options from the engine registry. An extension
must preserve the read-only and permission contracts and provide functional tests.

## Forecast allocation

All quantities are converted to the product stock unit. Existing reservations are
kept. Visible confirmed outbound movements are processed by scheduled date and ID,
using each free quant/owner supply pool and incoming quantity once. Explicitly
linked incoming supply is eligible for its linked demand, not unrelated demand.
Owner-constrained demands consume matching-owner stock. Hypothetical requirements
consume the remaining ledger after existing confirmed demand.

For BOM analysis, only uncovered finished/subassembly demand expands further.
Same-level shared components are aggregated. The remaining forecast pool is
retained across expansion levels so a component appearing at different levels
cannot reuse already allocated stock or incoming quantities. Variant applicability,
unit ratios, cycle detection and a twelve-level depth guard apply.

This is an advisory forecast. Allocation order is explicitly inferred and does
not promise that Odoo's reservation scheduler, manual operations or changes in
supplier delivery will reproduce it. Overlapping source location subtrees,
special removal strategies, consignment fulfillment, expiration rules from extra
addons and complex chained reservations require review in standard Forecast and
Detailed Operations. Lot/package counts are evidence, not a reconstruction of
all detailed reservation eligibility.

## Professional

- `sm.logistics.monitor` stores the owner, scope, analyzer, thresholds, batching,
  cursor, runtime budget, interval and notification policy.
- `sm.logistics.run` records each batch's timing, completed and failed checks.
- `sm.logistics.alert` stores the latest incidence, its first/last detection,
  workflow state and evidence.
- `sm.logistics.event` stores lifecycle events and evidence snapshots.

The incidence key combines monitor, root source, analyzer, stable finding code,
evidence reference and product. PostgreSQL enforces uniqueness. A row lock
serializes a monitor's cursor and reconciliation. Each source is processed inside
a savepoint. Reconciliation resolves only that successfully checked source's
incidences. It never resolves a whole scope based on a partial batch.

The cursor rotates across eligible source records. Previously alerted terminal
documents are included for resolution. A failed check is recorded and remains
eligible in a subsequent cycle. A configured record/depth/time budget can cause an
explicit incomplete result. Those results preserve active alerts.

One scheduler call selects at most ten due monitors and has a fifty-second outer
budget. The default monitor budget is twenty seconds, ten sources per batch and
two hundred records per analysis query/depth expansion. Time guards are cooperative
and cannot interrupt a SQL query already executing. Configure smaller scopes on
large databases and measure with real volumes before enabling broad monitoring.

Status transitions from Kanban, form buttons, the status bar and the monitor
are audited centrally by `sm.logistics.alert.write()`. Access is checked before
locking alert rows in ID order and reading their previous state. One event is
stored per actual transition. Resolution timestamps follow the target state,
and retrying a resolved write preserves its existing resolution date. Events
include previous/new state and the native create-user audit field. Existing
older events retain their original evidence without reconstructed transitions.

The Kanban expands all four state groups and supports moving cards both ways.
Its diagnostic fields are read-only for regrouping, while the workflow state
remains writable. Column order and labels stay fixed.

## Security

Native Odoo 19 `ir.model.access` grants and `ir.rule` domains provide company
restrictions and ownership rules. A shared abstract model applies live evidence
domains to both `_search()` and `_check_access()`. Related queries are built
with viewer permissions before testing alert/report membership.
Explicit global rules keep temporary reports and their findings private to
the report creator. Monitor configurations and
execution logs are private to the execution user. Alerts and incidence history
form a shared company inbox, restricted by the viewer's live document rights. The scheduled job switches from its
scheduler identity to that user for analysis and writes. It never diagnoses
business records under elevated cron privileges.

Additional access domains constrain existing report/alert evidence to SQL
subqueries built by the related business models' own access-controlled searches.
Thus revoked source or evidence permissions also affect search, graph, pivot,
export and history access. Company scopes apply before analysis. Cross-company
evidence is rejected; rule records shared across companies remain usable under
standard permissions. Responsibility assignment is not an access grant.

Own diagnosis, configuration and alert data are writable. Business models are
never written by the analyzers. Optional notifications use standard Odoo activity
and mail models only after explicit configuration.

## Standard Odoo capabilities retained

Forecasted inventory, Replenishment, stock reservation checks, BOM Overview,
procurement rules, stock tracing and native document smart buttons already solve
parts of these tasks. The addon explains those states across documents and gives
users a common diagnostics entry point. Replenishment, reservation execution and
planning remain Odoo operations. Current rules cannot establish the historical
reason why a document was originally created or omitted.

## Commercial demand trace

Professional's `models/demand.py` computes nonstored, non-sudo sales-order and
salesperson fields. A sales-order source stays scoped to that order. Stock
sources follow downstream destinations; consuming raw moves lead through their
manufacturing order to its finished and created-production destination moves.
Explicit manufacturing sales lines and native shared procurement references are
included when readable. Upstream traversal, product matching and Origin text
matching are excluded. Results are deduplicated and restricted to the alert
company, even when the viewer has several companies enabled.

Each trace is bounded to 24 expansions and 200 records per model/query budget.
Missing permissions and reached limits mark the trace as partial. Shared
references are disclosed without implying a per-order quantity allocation. The
current sales-order assignees are read with normal permissions, including
readable archived users. No business record is changed. Existing exception
snapshots and lifecycle history remain intact.
