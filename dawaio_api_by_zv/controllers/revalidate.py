from odoo import http
from odoo.http import request
from odoo.addons.dawaio_push_products_by_zv.models.dawaio_category import notify_nextjs_revalidate
from .auth import check_api_key, json_response


class DawaioRevalidateController(http.Controller):
    """
    Automatic cache revalidation on product/category/stock changes is handled
    directly in dawaio_push_products_by_zv (ProductTemplate, DawaioCategory, StockQuant).
    This controller also exposes POST /api/dawaio/v1/revalidate so external tools
    or scripts can trigger a full storefront sync on demand.
    """

    @http.route(
        "/api/dawaio/v1/revalidate",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def trigger_revalidate(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        tags = ["config", "home", "categories", "products", "pages"]
        ok = notify_nextjs_revalidate(request.env, tags)
        return json_response({"pushed": ok, "tags": tags})
