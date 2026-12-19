{
    "name": "Upgrade Inventory",
    "version": "19.0.1.0.1",
    "category": "Tools",
    "summary": "Inventory your Odoo installation before an upgrade",
    "description": """
Review installed addons, dependencies, custom fields and models, inherited
views, scheduled jobs and automations. Export a local technical inventory
to help scope an upgrade. No external service or target installation is required.
    """,
    "author": "Santa Marta AB",
    "website": "https://santamarta.se",
    "license": "LGPL-3",
    "application": True,
    "images": ["static/description/inventory.png"],
    "depends": ["web"],
    "data": ["views/upgrade_inventory.xml"],
    "assets": {
        "web.assets_backend": [
            "santamarta_upgrade_inventory/static/src/inventory.js",
            "santamarta_upgrade_inventory/static/src/inventory.xml",
            "santamarta_upgrade_inventory/static/src/inventory.css",
        ],
    },
}
