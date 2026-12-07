import base64
import json
import uuid
from odoo import SUPERUSER_ID, http
from odoo.http import request
from odoo.addons.dawaio_api_by_zv.controllers.auth import check_api_key, json_response
from odoo.addons.dawaio_api_by_zv.controllers.quote import get_delivery_zones
from ..models.res_partner import normalize_pk_phone


def _get_or_create_delivery_product(env):
    """Get or create a service product for the delivery fee line on Sale Orders."""
    ProductProduct = env["product.product"]
    prod = ProductProduct.search([("default_code", "=", "DAWAIO-DELIVERY")], limit=1)
    if not prod:
        prod = ProductProduct.create({
            "name": "Delivery Charges",
            "default_code": "DAWAIO-DELIVERY",
            "type": "service",
            "list_price": 0.0,
            "sale_ok": True,
            "purchase_ok": False,
            "taxes_id": [(5, 0, 0)],
        })
    return prod


class ZvOrderAndCustomerSyncController(http.Controller):

    @http.route(
        "/api/dawaio/v1/orders",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def create_order(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)

        try:
            body = json.loads(request.httprequest.data.decode("utf-8") or "{}")
        except Exception:
            return json_response({"error": "Invalid JSON body."}, status=400)

        idempotency_key = (
            request.httprequest.headers.get("Idempotency-Key")
            or body.get("idempotencyKey")
            or ""
        ).strip()

        SaleOrder = env["sale.order"]

        # Idempotency check — return existing order if already created
        if idempotency_key:
            existing = SaleOrder.search(
                [("dawaio_idempotency_key", "=", idempotency_key)],
                order="id asc",
            )
            if existing:
                return json_response({
                    "orders": [
                        {
                            "ref": o.name,
                            "token": o.dawaio_access_token,
                            "requiresPrescription": bool(o.dawaio_requires_rx),
                        }
                        for o in existing
                    ]
                })

        customer_data = body.get("customer") or {}
        shipping_data = body.get("shipping") or {}
        lines_data = body.get("lines") or []
        prescription_ids = body.get("prescriptionIds") or []

        customer_name = (customer_data.get("name") or "").strip()
        raw_phone = (customer_data.get("phone") or "").strip()
        norm_phone = normalize_pk_phone(raw_phone)

        if not norm_phone:
            return json_response({"error": "Customer mobile number is required."}, status=400)
        if not customer_name:
            return json_response({"error": "Customer full name is required."}, status=400)
        if not lines_data:
            return json_response({"error": "Order must contain at least one item."}, status=400)

        city = (shipping_data.get("city") or "").strip()
        address = (shipping_data.get("address") or "").strip()
        notes = (shipping_data.get("notes") or "").strip()

        zones = get_delivery_zones(env)
        zone = next(
            (z for z in zones if (z.get("city") or "").lower() == city.lower()),
            None,
        )
        if not zone:
            return json_response({"error": "We do not deliver to this city yet."}, status=400)

        # Validate products & live inventory
        ProductTemplate = env["product.template"]
        order_items = []
        subtotal = 0.0
        has_rx = False

        for item in lines_data:
            try:
                tmpl_id = int(item.get("productId") or 0)
                qty = int(item.get("qty") or 0)
            except (TypeError, ValueError):
                continue
            if qty <= 0:
                continue

            tmpl = ProductTemplate.browse(tmpl_id).exists()
            if not tmpl or not tmpl.storefront_published:
                return json_response(
                    {"error": "One or more products in your cart are no longer available."},
                    status=400,
                )

            avail_qty = tmpl._get_live_available_qty()
            if avail_qty <= 0:
                return json_response(
                    {"error": f"{tmpl.name} is out of stock."},
                    status=400,
                )

            static_max = tmpl.max_qty_per_order if tmpl.max_qty_per_order and tmpl.max_qty_per_order > 0 else 10
            effective_max = min(static_max, max(1, int(avail_qty)))
            if qty > effective_max:
                return json_response(
                    {"error": f"{tmpl.name}: maximum {effective_max} available per order."},
                    status=400,
                )

            variant = tmpl.product_variant_ids[:1]
            if not variant:
                return json_response(
                    {"error": f"No product variant found for {tmpl.name}."},
                    status=400,
                )

            unit_price = float(tmpl.list_price or 0.0)
            subtotal += unit_price * qty
            if tmpl.is_rx:
                has_rx = True

            order_items.append({
                "variant": variant,
                "name": tmpl.name,
                "qty": qty,
                "price_unit": unit_price,
                "is_rx": bool(tmpl.is_rx),
            })

        min_order = float(zone.get("minOrder", 0))
        free_above = float(zone.get("freeAbove", 3000))
        fee = float(zone.get("fee", 0))
        cod_limit = float(zone.get("codLimit", 0))

        if subtotal < min_order:
            return json_response(
                {"error": f"Minimum order in {zone['city']} is Rs {int(min_order):,}."},
                status=400,
            )

        delivery_fee = fee if subtotal < free_above else 0.0
        total = subtotal + delivery_fee
        if cod_limit > 0 and total > cod_limit:
            return json_response(
                {"error": f"Cash on delivery is limited to Rs {int(cod_limit):,} in {zone['city']}."},
                status=400,
            )

        # 1. Find or create Customer (res.partner) uniquely identified by phone number
        partner = env["res.partner"].find_or_create_dawaio_customer(
            name=customer_name,
            phone=norm_phone,
            city=city,
            address=address,
        )

        # 2. Build Sale Order lines
        order_line_vals = []
        for item in order_items:
            order_line_vals.append((
                0,
                0,
                {
                    "product_id": item["variant"].id,
                    "name": item["name"],
                    "product_uom_qty": item["qty"],
                    "price_unit": item["price_unit"],
                    "tax_id": [(5, 0, 0)],
                },
            ))

        if delivery_fee > 0:
            delivery_product = _get_or_create_delivery_product(env)
            order_line_vals.append((
                0,
                0,
                {
                    "product_id": delivery_product.id,
                    "name": f"Delivery Charges ({city})",
                    "product_uom_qty": 1,
                    "price_unit": delivery_fee,
                    "tax_id": [(5, 0, 0)],
                },
            ))

        token = str(uuid.uuid4())
        note_parts = [
            f"Customer Phone: {norm_phone}",
            f"Delivery Address: {address}, {city}",
        ]
        if notes:
            note_parts.append(f"Delivery Notes: {notes}")

        # 3. Create Sale Order (sale.order) in Odoo
        sale_order = SaleOrder.create({
            "partner_id": partner.id,
            "partner_invoice_id": partner.id,
            "partner_shipping_id": partner.id,
            "is_dawaio_web_order": True,
            "dawaio_phone": norm_phone,
            "dawaio_city": city,
            "dawaio_address": address,
            "dawaio_delivery_notes": notes or False,
            "dawaio_delivery_fee": delivery_fee,
            "dawaio_requires_rx": has_rx,
            "dawaio_idempotency_key": idempotency_key or False,
            "dawaio_access_token": token,
            "note": "\n".join(note_parts),
            "order_line": order_line_vals,
        })

        # Attach any uploaded prescription files to the Sale Order
        if prescription_ids:
            Attachment = env["ir.attachment"]
            for rx_id in prescription_ids:
                try:
                    att = Attachment.browse(int(rx_id)).exists()
                    if att and not att.res_id:
                        att.write({"res_model": "sale.order", "res_id": sale_order.id})
                except (TypeError, ValueError):
                    continue

        return json_response(
            {
                "orders": [
                    {
                        "ref": sale_order.name,
                        "token": token,
                        "requiresPrescription": has_rx,
                    }
                ]
            },
            status=201,
        )

    @http.route(
        "/api/dawaio/v1/orders/<string:ref>",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_order(self, ref, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)
        token = (params.get("token") or "").strip()
        phone = normalize_pk_phone(params.get("phone") or "")

        SaleOrder = env["sale.order"]
        order = SaleOrder.search(
            [("name", "=", ref), ("is_dawaio_web_order", "=", True)],
            limit=1,
        )
        if not order:
            return json_response({"error": "Order not found."}, status=404)

        token_ok = bool(token and order.dawaio_access_token and token == order.dawaio_access_token)
        phone_ok = bool(phone and order.dawaio_phone and phone == order.dawaio_phone)
        if not (token_ok or phone_ok):
            return json_response({"error": "Forbidden."}, status=403)

        return json_response(order._to_dawaio_order_dict())

    @http.route(
        "/api/dawaio/v1/auth/otp/request",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def request_otp_noop(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth
        return json_response({"ok": True})

    @http.route(
        "/api/dawaio/v1/auth/otp/verify",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def verify_otp_noop(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth
        env = request.env(user=SUPERUSER_ID)
        try:
            body = json.loads(request.httprequest.data.decode("utf-8") or "{}")
        except Exception:
            body = {}
        phone = normalize_pk_phone(body.get("phone") or "")
        partner = env["res.partner"].search([("phone", "=", phone)], limit=1) if phone else False
        return json_response({"name": partner.name if partner else None})

    @http.route(
        "/api/dawaio/v1/me",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_profile(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)
        phone = normalize_pk_phone(params.get("phone") or "")
        if not phone:
            return json_response({"phone": "", "addresses": []})

        Partner = env["res.partner"]
        partner = Partner.search([("phone", "=", phone)], limit=1)
        addresses = []
        if partner and partner.street and partner.city:
            addresses.append({"city": partner.city, "address": partner.street})

        return json_response({
            "phone": phone,
            "name": partner.name if partner else None,
            "addresses": addresses,
        })

    @http.route(
        "/api/dawaio/v1/me/orders",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_customer_orders(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)
        phone = normalize_pk_phone(params.get("phone") or "")
        if not phone:
            return json_response([])

        SaleOrder = env["sale.order"]
        orders = SaleOrder.search(
            [("is_dawaio_web_order", "=", True), ("dawaio_phone", "=", phone)],
            order="id desc",
            limit=50,
        )
        return json_response([o._to_dawaio_order_dict() for o in orders])

    @http.route(
        "/api/dawaio/v1/prescriptions",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def upload_prescription(self, **params):
        unauth = check_api_key(request)
        if unauth:
            return unauth

        env = request.env(user=SUPERUSER_ID)
        files = request.httprequest.files.getlist("files")
        phone = normalize_pk_phone(request.httprequest.form.get("phone") or "")
        if not files:
            return json_response({"error": "No prescription file provided."}, status=400)

        Attachment = env["ir.attachment"]
        first_id = None
        for f in files:
            raw = f.read()
            if not raw:
                continue
            att = Attachment.create({
                "name": f"Rx_{phone or 'web'}_{f.filename or 'prescription'}",
                "datas": base64.b64encode(raw).decode("ascii"),
                "mimetype": f.mimetype or "application/octet-stream",
            })
            if not first_id:
                first_id = str(att.id)

        return json_response({"id": first_id or str(uuid.uuid4())}, status=201)
