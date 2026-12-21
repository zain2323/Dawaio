from odoo import http
from odoo.addons.website.controllers.main import Website
from odoo.http import request


class DawaioHome(Website):
    """Serve the Dawaio homepage with live products and dynamic Odoo categories."""

    @http.route("/", auth="public", website=True, sitemap=True)
    def index(self, category=None, **kw):
        website = request.website
        cat_data = website._dw_category_tree()
        active_cat = website._dw_active_category(category)

        domain = list(website.sale_product_domain())
        if active_cat:
            domain.append(("public_categ_ids", "child_of", active_cat.id))

        products = request.env["product.template"].search(
            domain, order="website_sequence asc", limit=8
        )
        banners = request.env["dawaio.home.banner"].search(
            website.website_domain(), order="sequence asc, id asc"
        )
        interval_sec = website.dw_hero_banner_interval or 4
        interval_ms = max(3, min(5, interval_sec)) * 1000
        return request.render("dawaio_storefront.homepage", {
            "dw_products": [self._card(p) for p in products],
            "dw_categories": cat_data["roots"],
            "dw_cat_tree": cat_data,
            "dw_active_cat": active_cat,
            "dw_banners": banners,
            "dw_banner_interval_ms": interval_ms,
        })

    def _card(self, product):
        website = request.website
        pricelist = getattr(request, "pricelist", None)
        currency = pricelist.currency_id if pricelist else website.company_id.currency_id
        price, compare = product.list_price, 0.0
        try:
            info = product._get_combination_info(only_template=True)
            price = info.get("price", price)
            if info.get("has_discounted_price"):
                compare = info.get("list_price", 0.0)
            else:
                compare = info.get("compare_list_price") or 0.0
        except Exception:
            pass
        discount = int(round((1 - price / compare) * 100)) if compare and compare > price else 0

        sp = product.sudo()
        qty = None
        in_stock = True
        if sp.is_storable:
            variants = sp.product_variant_ids
            if variants:
                qty = max(0, int(sum(website._get_product_available_qty(v) for v in variants)))
            else:
                qty = max(0, int(sp.qty_available))
            in_stock = qty > 0 or bool(getattr(sp, "allow_out_of_stock_order", False))
        return {
            "rec": product,
            "price": price,
            "compare": compare if discount else 0.0,
            "discount": discount,
            "currency": currency,
            "qty": qty,
            "in_stock": in_stock,
            "has_image": bool(sp.image_1920),
            "single_variant": product.product_variant_count == 1,
            "variant_id": product.product_variant_id.id,
        }
