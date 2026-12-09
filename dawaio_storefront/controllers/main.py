from odoo import http
from odoo.addons.website.controllers.main import Website
from odoo.http import request


class DawaioHome(Website):
    """Serve the Dawaio homepage with live products from Odoo."""

    @http.route("/", auth="public", website=True, sitemap=True)
    def index(self, **kw):
        website = request.website
        products = request.env["product.template"].search(
            website.sale_product_domain(), order="website_sequence asc", limit=8
        )
        categories = request.env["product.public.category"].search(
            website.website_domain() + [("parent_id", "=", False)], limit=8
        )
        return request.render("dawaio_storefront.homepage", {
            "dw_products": [self._card(p) for p in products],
            "dw_categories": categories,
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
