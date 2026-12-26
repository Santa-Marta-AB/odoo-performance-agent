# User guide

## Diagnose a document

1. Open a product or supported logistics document.
2. Choose **Actions → Diagnose logistics**. You can also start from the app's
   **Diagnose** menu and select a document or product.
3. Choose the company and warehouse. A product's hypothetical quantity is entered
   in its stock unit. For actual documents, existing move demand is used.
4. Select an analyzer or **All analyzers**. An optional deadline overrides the
   stored required date for the diagnostic comparison.
5. Click **Diagnose**. Open a finding to read its explanation and evidence.
6. Use **Open evidence record** to navigate to the relevant rule or document.

Information findings include expected behavior, such as a future reservation date
or a manual replenishment policy. Warnings require review. Critical findings
identify uncovered demand or a route cycle. Severity is a diagnostic aid and
should be considered alongside confidence and the scope of visible data.

A confirmed finding is supported directly by a stored relationship or policy.
An inferred finding uses the current configuration or a forecast allocation.
An undetermined finding indicates unavailable context or an explicit budget limit.

A product template analyzes its variants independently. Select one variant when
you need a focused report. Free reports are temporary and can be vacuumed by
Odoo, normally after roughly an hour of inactivity. Professional maintains
persistent incidence history and provides standard list exports.

## Configure Professional monitoring

1. Open **Logistics Advisor → Configuration → Monitors** and create a monitor.
2. Set its company, warehouse, source model, analyzer and severity threshold.
   Delivery Risk requires sales orders. Product monitors evaluate one hypothetical
   stock unit per variant and should be used for configuration reviews rather
   than as a replacement for demand-driven movement monitoring.
3. Configure the horizon, records per batch, per-analysis record budget, runtime
   budget and interval. The horizon includes overdue operations and forward dates
   up to the configured number of days.
4. Keep notifications **Disabled** while validating the results.
5. Click **Run batch**. Open **Execution history** to inspect success and failures.
6. An administrator can activate the scheduled action **Logistics Advisor —
   bounded monitoring** in Odoo's technical scheduled actions. Each active monitor
   is considered when its own next execution time arrives.

A monitor belongs to its execution user and runs with that user's actual rights.
Its configuration and execution logs are private to that user. The exceptions
inbox and incidence history are shared with Inventory users in the same allowed
companies, subject to each viewer's current source and evidence permissions.
Responsibility assignment records who should follow up and grants no additional
access to restricted evidence.

Monitoring is configured separately for each warehouse and company. Archive an
existing monitor and create a new one when changing its scope after alerts have
been recorded. This preserves the meaning of its history.

## Review exceptions

The **Dashboard** combines six current-state indicators, open exceptions by
analyzer and severity, follow-up status, recorded detection/resolution history,
recent activity and the ten highest-priority exceptions. Orders at risk and
affected products count distinct orders and products, not repeated findings.

Choose a warehouse to scope the whole dashboard. The history selector changes
the daily history and activity feed. Current-state indicators and the priority
list continue to show the current situation. The dashboard refreshes every minute
and provides an explicit Refresh button. Its evidence-check timestamp is derived
from the latest visible alert verification.

Click an indicator, analyzer or status to open a filtered exception list. Click
a priority item or recent event to open its diagnosis and evidence. **View all
exceptions** provides standard Odoo list, form, chart and pivot views. The
**Exceptions** menu also offers kanban cards, and **Monitoring history** shows
execution results. Filter by product, warehouse, severity or responsible user.
Group, search and export with Odoo's standard tools.

### Sales demand and escalation

Each Professional exception shows the demanding sales orders that can be traced
through Odoo's stored sales lines, downstream stock movements and manufacturing
outputs. Open **Sales demand and escalation** to see the order number, customer,
current salesperson, commitment date and order status. The Sales orders smart
button opens the order directly or a list when several orders are linked.
Kanban cards, the exception list and the dashboard priority table also show this
commercial context. Dashboard order links open the native sales-order form.

**Salesperson** comes from the sales order. **Exception owner** is the person
assigned to investigate the exception; assigning one does not change the other.
A missing salesperson stays unassigned. The trace reflects current document
relationships and assignments, so no monitor rerun is necessary for existing
exceptions to display them.

A shared supply or procurement reference can link several orders. These links
do not allocate the exception quantity to each order. The trace explicitly notes
shared procurement references. It never guesses an order from a matching product
or a free-text Origin field. Product-only checks may therefore have no sales
order. Results are restricted to the exception company and the viewer's live
permissions; inaccessible links or a traversal limit produce a partial-trace
notice. Restricted orders must be reviewed by someone with the required access.

- **New** marks a first detection or a recurrence.
- **Acknowledged** records that someone has reviewed the exception.
- **Following up** records ongoing investigation.
- **Resolved** marks a closed exception. It can be selected manually or set
  automatically after a successful recheck no longer finds that incidence at
  the configured severity threshold.

Drag a card between any of the four state columns to update its status,
including backwards to correct a mistake. Empty columns remain visible. The
Exceptions board initially includes resolved cards; apply the Open filter when
you want to focus on active exceptions. Clear that filter to review closed cards.
You can also click a state in the exception form's status bar.

Every actual state change records the user, previous state and new state in
History. Repeating the same state produces no extra transition event. Closing an
exception sets its resolution date. Moving it back to an open state clears that
date and records a reopening. Earlier history entries remain available.

The next successful monitor check reconciles the exception with the current
cause. A cause that persists can reopen a manually closed card. A cause that has
disappeared can resolve a manually reopened card.

A repeated check updates the existing alert. Its first detection time is
preserved. Changed evidence, acknowledgements, follow-up, resolution and reopening
are recorded as history events. Failed and truncated checks preserve existing
alerts. Completed and cancelled documents with active alerts remain eligible for
rechecking and can therefore be resolved.

If a source or evidence record is deleted or becomes inaccessible, its stored
alert becomes inaccessible under the live access rules. Existing evidence is not
rewritten to claim a successful recheck. An administrator can inspect execution
logs and configure a new monitor when appropriate.

## Notifications

Notifications are disabled initially and the scheduler is inactive on installation.
After validating a monitor, select **Odoo activity** or **Email summary**. Only
new and reopened incidents generate notifications. Summaries are queued once per
batch and addressed to the execution user. Test-runner execution suppresses all
notifications. Normal Odoo email processing controls when queued mail is sent.

## Customer records and legacy demo navigation

Use **Diagnose** with your own accessible products and documents. The module
loads no sample product or Demo diagnosis menu. Updates remove the old demo
shortcut and remove its action when no customer menu reuses it. Existing products
are retained, including any old example product a customer may have changed or
used in transactions. Upgrade the Free base and Professional if installed.
