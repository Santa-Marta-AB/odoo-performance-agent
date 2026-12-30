# Santa Marta Master Data Check

Free, local, read-only diagnosis of Odoo product variants and contacts. LGPL-3.
No external service, transmission, activation key or subscription. Dependencies: web, product.

## Start

Install the app, assign **Master Data Check / Analyst**, select the authorized Odoo
companies and open **Master Data Check → Dashboard**. Run diagnosis uses defaults;
Configure lets you choose requirements, archived records and a per-model limit.
The Analyst role does not grant extra product/contact access. The ordinary Odoo
permissions and record rules still apply. Administrators receive Analyst by inheritance.

## Rules and interpretation

Repeated references, barcodes and tax identifiers are review evidence, not permission
to merge. Contact name/email matches are possible matches. Child contacts are excluded
from identity comparisons. Missing reference is enabled by default; missing barcode,
email and country are optional. Email checks examine syntax only. Active contacts
under visible archived parents are flagged for relationship review.

Records in different companies are not duplicate warnings. Cross-company comparisons
require a matching reference + normalized name (products) or tax identifier + country
(contacts), and display local differences as information. Shared records are a separate
scope. Different legal entities can intentionally maintain similar local records.

Findings, counts and review statuses are saved snapshots. Only the analyst who ran a
diagnosis can access it, with ALL its companies currently authorized and selected.
The Dashboard shows category mix, common findings, same-settings history and review
progress. Open **Master Data Check → Findings** for immediately visible evidence,
responsible people when present, and combined category, finding-type, review-status
and search filters. Click a Most frequent findings bar to open that finding type
in the same diagnosis. All finding types in the diagnosis are available in the
selector, including those outside the five chart bars. Status and type counts
refer to saved findings, not source rows. CSV export includes the entire saved
diagnosis, independently of display filters. Export is local and formula-escaped.
Reviewing/dismissing affects the diagnosis only. Open records uses current native access.

## Coverage and limits

The default limit is 5,000 records per model; configurable 100–20,000. At most 1,500
findings are saved, with up to 30 record examples per finding. Reaching a limit is
explicitly partial coverage: duplicates may be missed. Contacts include archived
parents as context; ordinary identity checks ignore archives unless enabled.
No completeness percentage or synthetic quality score is claimed.

No source writes, automatic corrections, merges, archive operations, permission changes,
business-report changes, scheduled scans, MDM synchronization or demo data are included.
This app is independent of Santa Marta Master Data Hub. No accounting/sales/inventory
transaction details are read. Standard list/form navigation remains standard Odoo.

Community is tested on 19.0 and 20.0. No Enterprise installation was available; no
Enterprise-specific compatibility claim is made. Custom addons require a hosting
installation that permits them.

Findings are grouped by check type, with product/contact, company, captured field
values and responsible user directly in the table. Differing company values are
highlighted. Review status applies to the matching finding group. Source rows can
be opened individually using current native permissions. Older snapshots that did
not collect field values are explicitly marked; create a new diagnosis to capture
values instead of silently substituting live data.

Within repeated-record checks, each independent matching set has its own numbered
separator and matching value. Pairs and larger sets stay together without mixing
records from other findings of the same type.

Returning from an opened source record restores the same diagnosis, category,
finding type, review status, search and record position, using native Odoo action/history state. Both browser
Back and Odoo breadcrumbs are supported. Data is fetched again with current
permissions; the navigation state contains view metadata, not report contents.
