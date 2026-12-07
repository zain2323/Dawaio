from odoo import http
from odoo.http import request
from .auth import check_api_key, json_response


def serialize_product_summary(tmpl):
    """Serialize a product.template record into the Next.js ProductSummary shape."""
    published_cats = tmpl.dawaio_category_ids.filtered("is_published")
    primary_cat = published_cats[0] if published_cats else (
        tmpl.dawaio_category_ids[0] if tmpl.dawaio_category_ids else False
    )

    avail_qty = tmpl.storefront_available_qty
    in_stock = bool(tmpl.storefront_in_stock)
    static_max = tmpl.max_qty_per_order if tmpl.max_qty_per_order and tmpl.max_qty_per_order > 0 else 10
    effective_max = min(static_max, max(1, int(avail_qty))) if in_stock else static_max

    slug = tmpl.slug or tmpl._slugify(tmpl.name)

    data = {
        "id": tmpl.id,
        "slug": slug,
        "name": tmpl.name or "",
        "dosageForm": tmpl.dosage_form or "tablet",
        "price": float(tmpl.list_price or 0.0),
        "isRx": bool(tmpl.is_rx),
        "inStock": in_stock,
        "availableQty": float(avail_qty),
        "categorySlug": primary_cat.slug if primary_cat else "medicines",
        "maxQtyPerOrder": effective_max,
    }

    if tmpl.generic_name:
        data["genericName"] = tmpl.generic_name
    if tmpl.strength:
        data["strength"] = tmpl.strength
    if tmpl.pack_size:
        data["packSize"] = tmpl.pack_size
    if tmpl.dawaio_brand_id:
        data["brandName"] = tmpl.dawaio_brand_id.name
        data["brandSlug"] = tmpl.dawaio_brand_id.slug
    elif tmpl.manufacturer:
        data["brandName"] = tmpl.manufacturer
        data["brandSlug"] = tmpl._slugify(tmpl.manufacturer)
    if tmpl.compare_price and tmpl.compare_price > tmpl.list_price:
        data["compareAtPrice"] = float(tmpl.compare_price)
    if tmpl.image_1920:
        data["image"] = {
            "url": f"/media/product/{tmpl.id}",
            "alt": tmpl.name or slug,
            "width": 800,
            "height": 800,
        }

    return data


def serialize_product_detail(tmpl, alternatives=None):
    """Serialize a product.template record into the Next.js ProductDetail shape."""
    data = serialize_product_summary(tmpl)
    published_cats = tmpl.dawaio_category_ids.filtered("is_published")
    primary_cat = published_cats[0] if published_cats else (
        tmpl.dawaio_category_ids[0] if tmpl.dawaio_category_ids else False
    )

    data["categoryName"] = primary_cat.name if primary_cat else "Medicines"
    data["images"] = [data["image"]] if data.get("image") else []

    description = tmpl.web_description or tmpl.description_sale or ""
    if description:
        data["description"] = description

    if tmpl.generic_name:
        comp = f"{tmpl.generic_name} {tmpl.strength or ''}".strip()
        data["composition"] = comp

    if tmpl.usage_info:
        data["usageInfo"] = tmpl.usage_info
    if tmpl.warnings:
        data["warnings"] = tmpl.warnings
    if tmpl.dawaio_brand_id:
        data["manufacturer"] = tmpl.manufacturer or tmpl.dawaio_brand_id.name
    elif tmpl.manufacturer:
        data["manufacturer"] = tmpl.manufacturer
    if tmpl.drap_reg_no:
        data["drapRegNo"] = tmpl.drap_reg_no
    if tmpl.seo_title:
        data["seoTitle"] = tmpl.seo_title
    if tmpl.seo_description:
        data["seoDescription"] = tmpl.seo_description
    if alternatives is not None:
        data["alternatives"] = alternatives

    return data


class DawaioProductsController(http.Controller):

    @http.route(
        "/api/dawaio/v1/products",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def list_products(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        Product = request.env["product.template"].sudo()
        domain = [("storefront_published", "=", True)]

        # Category filter
        cat_slug = (params.get("category") or "").strip()
        if cat_slug:
            Category = request.env["dawaio.category"].sudo()
            cat = Category.search([("slug", "=", cat_slug), ("is_published", "=", True)], limit=1)
            if not cat:
                return json_response({"items": [], "total": 0, "page": 1, "pageSize": 12})
            cat_ids = Category.search([("id", "child_of", cat.id)]).ids
            domain.append(("dawaio_category_ids", "in", cat_ids))

        # Brand filter
        brand_slug = (params.get("brand") or "").strip()
        if brand_slug:
            Brand = request.env["dawaio.brand"].sudo()
            brand = Brand.search([("slug", "=", brand_slug), ("is_published", "=", True)], limit=1)
            if not brand:
                return json_response({"items": [], "total": 0, "page": 1, "pageSize": 12})
            domain += [
                "|",
                ("dawaio_brand_id", "=", brand.id),
                ("manufacturer", "=ilike", brand.name),
            ]

        # Search query (name, generic_name, strength, manufacturer, brand)
        q = (params.get("q") or "").strip()
        if q:
            domain += [
                "|", "|", "|", "|",
                ("name", "ilike", q),
                ("generic_name", "ilike", q),
                ("strength", "ilike", q),
                ("manufacturer", "ilike", q),
                ("dawaio_brand_id.name", "ilike", q),
            ]

        # Rx / OTC filter
        rx_filter = (params.get("rx") or "").strip().lower()
        if rx_filter == "rx":
            domain.append(("is_rx", "=", True))
        elif rx_filter == "otc":
            domain.append(("is_rx", "=", False))

        # Sort order
        sort = (params.get("sort") or "relevance").strip()
        if sort == "price_asc":
            order = "list_price asc, name asc"
        elif sort == "price_desc":
            order = "list_price desc, name asc"
        elif sort == "name":
            order = "name asc"
        else:
            order = "id desc"

        records = Product.search(domain, order=order)

        # On-offer filter (compare_price > list_price)
        on_offer = str(params.get("on_offer") or "").lower() in ("true", "1")
        if on_offer:
            records = records.filtered(lambda p: p.compare_price and p.compare_price > p.list_price)

        # In-stock filter (computed field)
        in_stock = str(params.get("in_stock") or "").lower() in ("true", "1")
        if in_stock:
            records = records.filtered("storefront_in_stock")

        try:
            page = max(1, int(params.get("page") or 1))
        except ValueError:
            page = 1
        try:
            page_size = max(1, min(100, int(params.get("page_size") or 12)))
        except ValueError:
            page_size = 12

        total = len(records)
        offset = (page - 1) * page_size
        page_records = records[offset : offset + page_size]

        return json_response({
            "items": [serialize_product_summary(p) for p in page_records],
            "total": total,
            "page": page,
            "pageSize": page_size,
        })

    @http.route(
        "/api/dawaio/v1/products/suggest",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def suggest_products(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        q = (params.get("q") or "").strip()
        if len(q) < 2:
            return json_response({"products": [], "categories": []})

        Product = request.env["product.template"].sudo()
        Category = request.env["dawaio.category"].sudo()

        prods = Product.search(
            [
                ("storefront_published", "=", True),
                "|", "|",
                ("name", "ilike", q),
                ("generic_name", "ilike", q),
                ("strength", "ilike", q),
            ],
            limit=6,
        )
        cats = Category.search(
            [("is_published", "=", True), ("name", "ilike", q)],
            limit=3,
        )

        return json_response({
            "products": [
                {
                    k: v
                    for k, v in serialize_product_summary(p).items()
                    if k in ("slug", "name", "genericName", "strength", "price", "isRx", "dosageForm", "image")
                }
                for p in prods
            ],
            "categories": [{"slug": c.slug, "name": c.name} for c in cats],
        })

    @http.route(
        "/api/dawaio/v1/products/<string:slug>",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_product_detail(self, slug, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        Product = request.env["product.template"].sudo()
        tmpl = Product.search(
            [("slug", "=", slug), ("storefront_published", "=", True)],
            limit=1,
        )
        if not tmpl:
            return json_response({"error": "Product not found."}, status=404)

        alternatives = self._find_alternatives(tmpl)
        return json_response(serialize_product_detail(tmpl, alternatives=alternatives))

    @http.route(
        "/api/dawaio/v1/products/<string:slug>/alternatives",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_product_alternatives(self, slug, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        Product = request.env["product.template"].sudo()
        tmpl = Product.search(
            [("slug", "=", slug), ("storefront_published", "=", True)],
            limit=1,
        )
        if not tmpl:
            return json_response([])

        return json_response(self._find_alternatives(tmpl))

    def _find_alternatives(self, tmpl):
        Product = request.env["product.template"].sudo()
        alternatives = Product.browse()
        if tmpl.generic_name:
            alternatives |= Product.search(
                [
                    ("storefront_published", "=", True),
                    ("id", "!=", tmpl.id),
                    ("generic_name", "=ilike", tmpl.generic_name),
                ],
                limit=8,
            )
        if len(alternatives) < 8 and tmpl.dawaio_category_ids:
            more = Product.search(
                [
                    ("storefront_published", "=", True),
                    ("id", "!=", tmpl.id),
                    ("id", "not in", alternatives.ids),
                    ("dawaio_category_ids", "in", tmpl.dawaio_category_ids.ids),
                ],
                limit=8 - len(alternatives),
            )
            alternatives |= more
        return [serialize_product_summary(p) for p in alternatives]
