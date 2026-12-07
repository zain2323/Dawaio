import json
from odoo import SUPERUSER_ID, http
from odoo.http import request
from .auth import check_api_key, json_response
from .categories import ensure_brands_from_manufacturers, serialize_brand, serialize_category
from .products import serialize_product_summary

DEFAULT_DELIVERY_ZONES = [
    {
        "city": "Karachi",
        "fee": 150,
        "freeAbove": 3000,
        "minOrder": 500,
        "codLimit": 30000,
        "etaText": "Same day if ordered before 4 pm",
    },
    {
        "city": "Lahore",
        "fee": 200,
        "freeAbove": 3500,
        "minOrder": 600,
        "codLimit": 25000,
        "etaText": "Next day",
    },
    {
        "city": "Islamabad",
        "fee": 200,
        "freeAbove": 3500,
        "minOrder": 600,
        "codLimit": 25000,
        "etaText": "Next day",
    },
]

DEFAULT_PAGES = [
    {
        "slug": "about",
        "title": "About Dawaio",
        "group": "info",
        "updatedAt": "2026-10-01T00:00:00.000Z",
        "summary": "Who we are and how we work.",
        "body": [
            {
                "paragraphs": [
                    "Dawaio is a pharmacy that delivers. Every order is prepared by our team and every prescription medicine is checked by a registered pharmacist before it leaves the shop.",
                    "We only sell stock that is within its expiry date, and we pick the batch that expires first so nothing sits on a shelf longer than it should.",
                ]
            }
        ],
    },
    {
        "slug": "how-prescriptions-work",
        "title": "Ordering with a prescription",
        "group": "health",
        "updatedAt": "2026-10-01T00:00:00.000Z",
        "summary": "What happens between upload and delivery.",
        "body": [
            {
                "heading": "Add your medicines",
                "paragraphs": [
                    "Products marked Rx need a valid prescription. Add them to your cart as usual."
                ],
            },
            {
                "heading": "Upload your prescription",
                "paragraphs": [
                    "At checkout, upload a clear photo or PDF showing the doctor's details, the date, your name and the medicines prescribed."
                ],
            },
        ],
    },
]


def get_delivery_zones(env):
    raw = env["ir.config_parameter"].sudo().get_param("dawaio.delivery_zones")
    if raw:
        try:
            zones = json.loads(raw)
            if isinstance(zones, list) and zones:
                return zones
        except Exception:
            pass
    return DEFAULT_DELIVERY_ZONES


class DawaioQuoteController(http.Controller):

    @http.route(
        "/api/dawaio/v1/quote",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def calculate_quote(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        try:
            body = json.loads(request.httprequest.data.decode("utf-8") or "{}")
        except Exception:
            return json_response({"error": "Invalid JSON body."}, status=400)

        city = (body.get("city") or "").strip()
        lines = body.get("lines") or []

        zones = get_delivery_zones(request.env)
        zone = next(
            (z for z in zones if (z.get("city") or "").lower() == city.lower()),
            None,
        )

        Product = request.env["product.template"].sudo()
        issues = []
        subtotal = 0.0
        has_rx = False

        for line in lines:
            try:
                product_id = int(line.get("productId") or 0)
                qty = int(line.get("qty") or 0)
            except (TypeError, ValueError):
                continue

            if qty <= 0:
                continue

            tmpl = Product.browse(product_id).exists()
            if not tmpl or not tmpl.storefront_published:
                issues.append({
                    "productId": product_id,
                    "message": "This product is no longer available.",
                })
                continue

            avail_qty = tmpl._get_live_available_qty()
            if avail_qty <= 0:
                issues.append({
                    "productId": tmpl.id,
                    "message": f"{tmpl.name} is out of stock.",
                })
            else:
                static_max = tmpl.max_qty_per_order if tmpl.max_qty_per_order and tmpl.max_qty_per_order > 0 else 10
                effective_max = min(static_max, max(1, int(avail_qty)))
                if qty > effective_max:
                    issues.append({
                        "productId": tmpl.id,
                        "message": f"{tmpl.name}: maximum {effective_max} available per order.",
                    })

            subtotal += float(tmpl.list_price or 0.0) * qty
            if tmpl.is_rx:
                has_rx = True

        if not zone:
            issues.append({"message": "We do not deliver to this city yet."})

        free_above = float(zone.get("freeAbove", 3000)) if zone else 0.0
        fee = float(zone.get("fee", 0)) if zone else 0.0
        min_order = float(zone.get("minOrder", 0)) if zone else 0.0
        cod_limit = float(zone.get("codLimit", 0)) if zone else 0.0

        delivery_fee = fee if (zone and subtotal < free_above) else 0.0
        total = subtotal + delivery_fee

        if zone and subtotal < min_order:
            issues.append({
                "message": f"Minimum order in {zone['city']} is Rs {int(min_order):,}.",
            })
        if zone and cod_limit > 0 and total > cod_limit:
            issues.append({
                "message": f"Cash on delivery is limited to Rs {int(cod_limit):,} in {zone['city']}.",
            })

        return json_response({
            "subtotal": subtotal,
            "deliveryFee": delivery_fee,
            "total": total,
            "hasRx": has_rx,
            "minOrder": min_order,
            "codLimit": cod_limit,
            "issues": issues,
        })

    @http.route(
        "/api/dawaio/v1/config",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_site_config(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)
        ensure_brands_from_manufacturers(env)
        Category = env["dawaio.category"]
        Brand = env["dawaio.brand"]
        cats = Category.search([("is_published", "=", True)], order="sequence asc, name asc")
        brands = Brand.search([("is_published", "=", True)], order="sequence asc, name asc")
        zones = get_delivery_zones(env)

        return json_response({
            "name": "Dawaio",
            "tagline": "Your pharmacist, delivered.",
            "phone": "0300 000 0000",
            "whatsapp": "923000000000",
            "email": "care@dawaio.pk",
            "address": "Karachi, Pakistan",
            "social": [
                {"label": "Facebook", "href": "https://facebook.com"},
                {"label": "Instagram", "href": "https://instagram.com"},
            ],
            "announcement": "Cash on delivery. Genuine, in-date medicines checked by a registered pharmacist.",
            "headerMenu": [
                {"id": 1, "label": "All products", "href": "/products"},
                {
                    "id": 2,
                    "label": "Categories",
                    "href": "/categories",
                    "children": [
                        {"id": 100 + c.id, "label": c.name, "href": f"/categories/{c.slug}"}
                        for c in cats
                    ],
                },
                {
                    "id": 5,
                    "label": "Brands",
                    "href": "/brands",
                    "children": [
                        {"id": 500 + b.id, "label": b.name, "href": f"/brands/{b.slug}"}
                        for b in brands
                    ],
                },
                {"id": 3, "label": "Offers", "href": "/offers"},
                {"id": 4, "label": "Health guides", "href": "/health"},
            ],
            "footerMenu": [
                {
                    "title": "Shop",
                    "items": [
                        {"id": 11, "label": "All products", "href": "/products"},
                        {"id": 12, "label": "Categories", "href": "/categories"},
                        {"id": 14, "label": "Shop by brand", "href": "/brands"},
                        {"id": 13, "label": "Offers", "href": "/offers"},
                    ],
                },
                {
                    "title": "Dawaio",
                    "items": [
                        {"id": 21, "label": "About us", "href": "/pages/about"},
                        {"id": 23, "label": "Health guides", "href": "/health"},
                    ],
                },
            ],
            "licence": {
                "drugLicenceNo": "DRAP Verified Pharmacy",
                "pharmacistName": "Registered Pharmacist",
                "pharmacistRegNo": "Category-A",
                "disclaimer": "Prescription medicines are supplied only against a valid prescription verified by our pharmacist.",
            },
            "rxUploadEnabled": True,
            "codNote": "Pay in cash when your order arrives.",
            "deliveryZones": zones,
        })

    @http.route(
        "/api/dawaio/v1/home",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_home_sections(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)
        ensure_brands_from_manufacturers(env)
        Category = env["dawaio.category"]
        Brand = env["dawaio.brand"]
        Product = env["product.template"]

        cats = Category.search([("is_published", "=", True)], order="sequence asc, name asc")
        brands = Brand.search([("is_published", "=", True)], order="sequence asc, name asc")
        featured = Product.search([("storefront_published", "=", True)], order="id desc", limit=8)

        sections = [
            {
                "id": 1,
                "type": "category_grid",
                "title": "Shop by category",
                "categories": [serialize_category(c) for c in cats],
            },
            {
                "id": 2,
                "type": "brand_grid",
                "title": "Shop by brand",
                "brands": [serialize_brand(b) for b in brands],
            },
            {
                "id": 3,
                "type": "product_row",
                "title": "Featured medicines & essentials",
                "subtitle": "Live inventory directly from our pharmacy",
                "href": "/products",
                "products": [serialize_product_summary(p) for p in featured],
            },
        ]
        return json_response(sections)

    @http.route(
        "/api/dawaio/v1/pages",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def list_pages(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth
        group = (params.get("group") or "").strip()
        pages = [p for p in DEFAULT_PAGES if not group or p["group"] == group]
        return json_response(pages)

    @http.route(
        "/api/dawaio/v1/pages/<string:slug>",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_page(self, slug, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth
        page = next((p for p in DEFAULT_PAGES if p["slug"] == slug), None)
        if not page:
            return json_response({"error": "Page not found."}, status=404)
        return json_response(page)
