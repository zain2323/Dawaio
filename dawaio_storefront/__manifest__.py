{
    "name": "Dawaio Storefront",
    "summary": "Online pharmacy storefront built on Odoo eCommerce, driven by your inventory",
    "version": "18.0.1.0.0",
    "category": "Website/Website",
    "license": "LGPL-3",
    "depends": ["website_sale", "website_sale_stock"],
    "data": [
        "security/ir.model.access.csv",
        "views/backend_views.xml",
        "views/home_banner_views.xml",
        "views/site_shell.xml",
        "views/homepage.xml",
        "views/product_page.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "dawaio_storefront/static/src/scss/dawaio.scss",
            "dawaio_storefront/static/src/js/dawaio.js",
        ],
    },
    "installable": True,
    "application": False,
}
