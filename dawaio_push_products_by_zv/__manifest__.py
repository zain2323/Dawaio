{
    "name": "Dawaio Push Products",
    "version": "18.0.1.0.0",
    "summary": "Storefront categories, product publishing fields and live stock flag for the Dawaio website.",
    "author": "Zaid Vohra",
    "category": "Pharmacy/Dawaio",
    "license": "LGPL-3",
    "depends": [
        "product",
        "stock",
        "sale_management",
    ],
    "data": [
        "security/dawaio_security.xml",
        "security/ir.model.access.csv",
        "views/dawaio_category_views.xml",
        "views/dawaio_brand_views.xml",
        "views/product_template_views.xml",
        "views/dawaio_menus.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}
