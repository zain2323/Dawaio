from odoo import http
from odoo.exceptions import UserError
from odoo.http import request


def _safe_redirect(url):
    if url and isinstance(url, str) and url.startswith("/") and not url.startswith("//"):
        return url
    return "/shop/cart"


def _parse_float(value):
    try:
        return max(float(value or 0.0), 0.0)
    except (TypeError, ValueError):
        return 0.0


class DawaioWebsiteWalletController(http.Controller):

    @http.route(
        "/shop/dawaio_wallet/apply",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def website_apply_wallet(self, wallet_amount=0.0, points=0.0, redirect="/shop/cart", **kw):
        order = request.website.sale_get_order()
        target = _safe_redirect(redirect)
        if not order or order.state not in ("draft", "sent"):
            return request.redirect(target)
        if order.partner_id != request.env.user.partner_id:
            return request.redirect(target)
        try:
            order.sudo().dawaio_apply_wallet_and_points(
                wallet_amount=_parse_float(wallet_amount),
                points=_parse_float(points),
            )
            request.session.pop("dawaio_wallet_error", None)
        except UserError as err:
            request.session["dawaio_wallet_error"] = err.args[0]
        return request.redirect(target)

    @http.route(
        "/shop/dawaio_wallet/remove",
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def website_remove_wallet(self, redirect="/shop/cart", **kw):
        order = request.website.sale_get_order()
        target = _safe_redirect(redirect)
        if order and order.state in ("draft", "sent") and order.partner_id == request.env.user.partner_id:
            order.sudo()._dawaio_remove_redemption()
            request.session.pop("dawaio_wallet_error", None)
        return request.redirect(target)
