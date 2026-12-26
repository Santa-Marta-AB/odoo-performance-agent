# Logistics Advisor

Santa Marta AB's local logistics diagnosis for Odoo 19 Community.

Open **Logistics Advisor → Diagnose**, or choose **Actions → Diagnose logistics**
on a product variant, product template, sales order, purchase order,
manufacturing order, transfer or stock move. Select the company, warehouse,
analyzer and optional required date, then click **Diagnose**.

## Included analyzers

- **Procurement Doctor** follows Odoo's current pull-rule selection, route
  priorities, MTO/MTS/hybrid policy, vendor fallback and manufacturing BOM lookup.
- **Shortage Analyzer** compares actual stock-move demand or hypothetical product
  requirements with visible free stock, reservations and confirmed incoming moves.
  It expands uncovered BOM requirements through variant-aware, unit-converted
  component levels and shares each forecast supply pool across competing demands.
- **Reservation Analyzer** explains draft, bypassed, manual, future-dated,
  upstream-waiting and incomplete reservations. Evidence includes source location,
  quantities, owner restrictions and visible lot/package counts.
- **Document Flow** follows stored stock-move, sales, purchase, transfer and
  manufacturing relationships. Shared links remain shared.
- **Delivery Risk Monitor**, when requested manually on a sales order, compares
  visible shortages and upstream operation dates against the customer commitment.
  It checks linked manufacturing components and avoids treating on-time pending
  supply as an automatic delivery failure.

Each finding contains an observation, current rule/data explanation, evidence,
a suggested action and confidence classification. Follow **Open evidence record**
to inspect the source document with your existing Odoo permissions.

## Installation

Place `santamarta_logistics_advisor` on your addons path, update the Apps list and
install **Logistics Advisor**. It depends on Inventory, Sales/Inventory,
Purchase/Inventory and Manufacturing. This integrated first edition installs
those standard modules if necessary. Users need Inventory user access and the
standard access rights for the documents being inspected. Additional purchase or
manufacturing rights can be required for those analyses.

The module uses native Odoo 19 ACLs and record rules, with additional live
evidence restrictions on searches and direct reads. Units, reserved quantities,
vendor selection and the Owl dashboard are adapted to Odoo 19 APIs.
Enterprise compatibility is a design target and has not been tested with
Enterprise source or an Enterprise installation.

## Editions

The Free addon has all five manual analyzers and temporary reports. It requires
no Professional addon or external service. **Logistics Advisor Professional**
extends it with periodic monitoring, persisted exceptions, lifecycle history,
charts, filtering, pivot analysis, exports and optional notifications. No payment
or external license-check service is implemented.

## Read-only diagnostics

Analysis never executes procurement, reserves stock, confirms documents or alters
business configuration. Diagnostic execution in the Free addon stores temporary
reports. Professional stores its own configuration, runs, alerts, history and,
when explicitly enabled, Odoo activities or email summaries.

The standard engine methods for running procurements and changing quantities are
never called. The stock-availability helper that elevates to superuser in Odoo 19
is deliberately replaced by an access-controlled ORM read of visible quants.

## Documentation

- [User guide](docs/USER_GUIDE.md)
- [Release notes](docs/RELEASE_NOTES.md)
- [Architecture, extension points and scope](docs/ARCHITECTURE.md)
- [Odoo 19 technical adaptation](docs/PORTING_19.md)
- [Verification results and limitations](docs/VERIFICATION.md)
- [Odoo Apps description](docs/ODOO_APPS_DRAFT.md)

## Functional tests

Run in a disposable database with the project Python environment and addons path.

```bash
python odoo-bin -d sm_logistics_verify \
  -i santamarta_logistics_advisor,santamarta_logistics_advisor_pro \
  --test-enable --test-tags logistics_advisor \
  --stop-after-init --no-http --max-cron-threads=0
```

Synthetic tests create their own fixtures and roll them back. Notifications are
suppressed when Odoo's test runner is active. The distributed addon creates no
example product or demo navigation, including in databases with Odoo demo data.
Internal demonstration scenarios are maintained separately in the development
workspace's tools/logistics_advisor_lab directory.

Copyright Santa Marta AB. Licensed under LGPL-3.
