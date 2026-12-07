{
    "name": "ZV Order and Customer Sync",
    "version": "18.0.1.0.0",
    "summary": "Creates or updates customers (uniquely by phone number) and creates Odoo Sale Orders from Dawaio website checkout.",
    "author": "Zaid Vohra",
    "category": "Pharmacy/Dawaio",
    "license": "LGPL-3",
    "depends": [
        "sale_management",
        "dawaio_push_products_by_zv",
        "dawaio_api_by_zv",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/sale_order_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
