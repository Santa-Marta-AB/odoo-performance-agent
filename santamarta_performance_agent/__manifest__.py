{
    "name": "Performance Agent",
    "version": "19.0.1.0.0",
    "category": "Tools",
    "summary": "Local performance dashboard for Odoo administrators",
    "description": """
Monitor host utilization, Odoo activity, PostgreSQL, scheduled jobs and sampled
request timings from an administrator dashboard inside Odoo. Metrics are stored
in the local Odoo database. Request samples contain durations and fixed application
categories.
    """,
    "author": "Santa Marta AB",
    "website": "https://santamarta.se",
    "license": "LGPL-3",
    "application": True,
    "installable": True,
    "images": ["static/description/dashboard.png"],
    "depends": ["web"],
    "data": [
        "security/ir.model.access.csv",
        "views/dashboard.xml",
        "data/cron.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "santamarta_performance_agent/static/src/dashboard.js",
            "santamarta_performance_agent/static/src/dashboard.xml",
            "santamarta_performance_agent/static/src/dashboard.css",
        ],
    },
}
