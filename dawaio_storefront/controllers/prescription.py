import base64
import json
import os
import re

from odoo import _, http
from odoo.addons.website_sale.controllers.main import WebsiteSale
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.tools.json import scriptsafe as json_scriptsafe

MAX_PRESCRIPTION_SIZE = 10 * 1024 * 1024  # 10 MB

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def _json_http_response(payload, status=200):
    return request.make_response(
        json.dumps(payload),
        headers=[("Content-Type", "application/json; charset=utf-8")],
        status=status,
    )


def _detect_allowed_mimetype(raw_bytes):
    """Detect canonical MIME type strictly from file header magic bytes."""
    if raw_bytes.startswith(b"%PDF-"):
        return "application/pdf"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    return None


def _sanitize_filename(filename, product_name=""):
    base = os.path.basename((filename or "").replace("\\", "/")).strip()
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or "prescription"
    safe_prod = re.sub(r"[^A-Za-z0-9]+", "_", (product_name or "")).strip("_")[:40]
    if safe_prod:
        return f"Rx_{safe_prod}_{safe_stem[:60]}{ext}"
    return f"Rx_{safe_stem[:80]}{ext}"


class DawaioWebsiteSale(WebsiteSale):
    """Enforce prescription validation during checkout and handle secure uploads."""

    @http.route()
    def address(self, **kw):
        response = super().address(**kw)
        order = request.website.sale_get_order()
        if order and order.state in ("draft", "sent"):
            order._dw_sync_delivery_fee()
        return response

    def _check_cart(self, order_sudo):
        redirection = super()._check_cart(order_sudo)
        if redirection:
            return redirection
        missing_lines = order_sudo._dw_missing_prescription_lines()
        if missing_lines:
            names = ", ".join(missing_lines.mapped("product_id.display_name"))
            order_sudo.shop_warning = _(
                "Please upload a valid prescription before checkout for: %s", names
            )
            return request.redirect("/shop/cart")
        return None

    @http.route(
        "/dawaio/prescription/upload_and_add",
        type="http",
        auth="public",
        methods=["POST"],
        website=True,
        csrf=True,
    )
    def upload_prescription_and_add_to_cart(self, **post):
        """Validate and store a prescription file privately, then add/update the cart line."""
        # 1. Validate uploaded file presence, extension, size, and magic bytes.
        upload = request.httprequest.files.get("prescription_file")
        if not upload or not upload.filename:
            return _json_http_response(
                {"success": False, "error": _("Please select a prescription file to upload.")},
                status=400,
            )

        ext = os.path.splitext(upload.filename)[1].lower()
        expected_mime = ALLOWED_EXTENSIONS.get(ext)
        if not expected_mime:
            return _json_http_response(
                {
                    "success": False,
                    "error": _(
                        "Unsupported file type. Allowed formats: PDF, JPG, JPEG, PNG, WEBP."
                    ),
                },
                status=400,
            )

        raw = upload.stream.read(MAX_PRESCRIPTION_SIZE + 1)
        if not raw:
            return _json_http_response(
                {"success": False, "error": _("The uploaded file is empty.")},
                status=400,
            )
        if len(raw) > MAX_PRESCRIPTION_SIZE:
            return _json_http_response(
                {
                    "success": False,
                    "error": _("Prescription file is too large. Maximum allowed size is 10 MB."),
                },
                status=400,
            )

        detected_mime = _detect_allowed_mimetype(raw)
        if not detected_mime or detected_mime != expected_mime:
            return _json_http_response(
                {
                    "success": False,
                    "error": _(
                        "File content does not match a valid PDF, JPG, PNG, or WEBP document."
                    ),
                },
                status=400,
            )

        # 2. Validate product and variant parameters.
        try:
            product_id = int(post.get("product_id") or 0)
        except (TypeError, ValueError):
            product_id = 0
        product = request.env["product.product"].sudo().browse(product_id).exists()
        if not product or not product._is_add_to_cart_allowed():
            return _json_http_response(
                {"success": False, "error": _("The selected product cannot be added to the cart.")},
                status=400,
            )

        # Parse optional variant/custom attribute parameters safely.
        product_custom_attribute_values = None
        raw_custom = post.get("product_custom_attribute_values")
        if raw_custom:
            try:
                product_custom_attribute_values = json_scriptsafe.loads(raw_custom)
            except Exception:
                product_custom_attribute_values = None

        no_variant_attribute_value_ids = None
        raw_no_variant_vals = post.get("no_variant_attribute_values")
        if raw_no_variant_vals:
            try:
                parsed = json_scriptsafe.loads(raw_no_variant_vals)
                if isinstance(parsed, list):
                    no_variant_attribute_value_ids = [
                        int(v["value"]) for v in parsed if isinstance(v, dict) and "value" in v
                    ]
            except Exception:
                no_variant_attribute_value_ids = None

        # 3. Get or create the current draft sale order.
        sale_order = request.website.sale_get_order(force_create=True)
        if sale_order.state != "draft":
            request.session["sale_order_id"] = None
            sale_order = request.website.sale_get_order(force_create=True)

        # Optional existing line_id (e.g. uploading missing prescription directly from /shop/cart).
        line_id = None
        set_qty = 0
        add_qty = 1
        raw_line_id = post.get("line_id")
        if raw_line_id:
            try:
                candidate_line = request.env["sale.order.line"].sudo().browse(int(raw_line_id)).exists()
            except (TypeError, ValueError):
                candidate_line = request.env["sale.order.line"]
            if not candidate_line or candidate_line.order_id.id != sale_order.id:
                return _json_http_response(
                    {"success": False, "error": _("Invalid cart line.")},
                    status=400,
                )
            line_id = candidate_line.id
            set_qty = int(candidate_line.product_uom_qty or 1)
            add_qty = 0
        else:
            try:
                add_qty = max(1, int(float(post.get("add_qty") or 1)))
            except (TypeError, ValueError):
                add_qty = 1

        # 4. Create non-public ir.attachment linked to this sale order, then update cart atomically.
        safe_name = _sanitize_filename(upload.filename, product.display_name)
        try:
            attachment = request.env["ir.attachment"].sudo().create({
                "name": safe_name,
                "type": "binary",
                "datas": base64.b64encode(raw).decode("ascii"),
                "mimetype": detected_mime,
                "res_model": "sale.order",
                "res_id": sale_order.id,
                "public": False,
                "access_token": False,
            })

            values = sale_order.with_context(
                _dw_verified_prescription_id=attachment.id
            )._cart_update(
                product_id=product.id,
                line_id=line_id,
                add_qty=add_qty,
                set_qty=set_qty,
                product_custom_attribute_values=product_custom_attribute_values,
                no_variant_attribute_value_ids=no_variant_attribute_value_ids,
            )

            created_line = (
                request.env["sale.order.line"].sudo().browse(values.get("line_id")).exists()
                if values.get("line_id")
                else request.env["sale.order.line"]
            )
            if not created_line or created_line.product_uom_qty <= 0:
                warning_msg = values.get("warning") or _(
                    "This product could not be added to your cart."
                )
                request.env.cr.rollback()
                return _json_http_response(
                    {"success": False, "error": warning_msg},
                    status=400,
                )
        except (UserError, ValidationError) as err:
            request.env.cr.rollback()
            return _json_http_response(
                {"success": False, "error": str(err)},
                status=400,
            )

        request.session["website_sale_cart_quantity"] = sale_order.cart_quantity
        express = str(post.get("express") or "").lower() in ("1", "true", "yes")
        redirect_url = "/shop/checkout" if express else "/shop/cart"

        notification_info = self._get_cart_notification_information(
            sale_order, [created_line.id]
        )
        notification_info["warning"] = values.get("warning") or ""

        return _json_http_response({
            "success": True,
            "line_id": created_line.id,
            "quantity": values.get("quantity", created_line.product_uom_qty),
            "cart_quantity": sale_order.cart_quantity,
            "warning": values.get("warning") or "",
            "filename": attachment.name,
            "redirect_url": redirect_url,
            "notification_info": notification_info,
        })
