# Santa Marta Performance Agent

Performance monitoring for Odoo Community 19.0. Open **Performance** from
the Odoo app menu with an administrator account. The module needs only Odoo
and its standard web client. All measurements stay in the Odoo database.

## Installation

Copy the `santamarta_performance_agent` directory into an addons path, update
the Odoo apps list and install **Performance Agent**. The first capture is
available after the scheduled job runs.

## Measurements

- CPU, memory, disk, active users and sessions, Odoo processes, PostgreSQL
  connections and scheduled jobs.
- Approximately 1% of HTTP dispatches are sampled. Samples keep duration and a
  fixed application category. Paths, request arguments and user identities are
  excluded.
- Request samples are retained for 24 hours. Aggregate snapshots are collected
  every five minutes and retained for seven days. The dashboard offers one,
  six and 24-hour views.
- CPU and process metrics rely on Linux `/proc`. PostgreSQL activity visibility
  depends on database permissions. Unavailable values appear as missing.
- Users and sessions are counted from Odoo 19's device activity logs for the
  last hour. The logs are refreshed approximately hourly, so these counts do
  not show who is currently connected. The addon stores only aggregate counts.
- Response times reflect sampled server processing. Low sample counts may be
  unrepresentative.

Licensed under LGPL-3.
