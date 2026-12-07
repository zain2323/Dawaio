from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    is_dawaio_web_order = fields.Boolean(
        string="Dawaio Website Order",
        default=False,
        index=True,
    )
    dawaio_phone = fields.Char(
        string="Customer Phone",
        index=True,
    )
    dawaio_city = fields.Char(
        string="Delivery City",
    )
    dawaio_address = fields.Text(
        string="Delivery Address",
    )
    dawaio_delivery_notes = fields.Text(
        string="Delivery Notes",
    )
    dawaio_delivery_fee = fields.Float(
        string="Website Delivery Fee",
        default=0.0,
    )
    dawaio_requires_rx = fields.Boolean(
        string="Prescription Required",
        default=False,
    )
    dawaio_idempotency_key = fields.Char(
        string="Website Idempotency Key",
        index=True,
        copy=False,
    )
    dawaio_access_token = fields.Char(
        string="Website Order Token",
        index=True,
        copy=False,
    )

    def _to_dawaio_order_dict(self):
        """Serialize a sale.order record into the Next.js Order shape."""
        self.ensure_one()
        if self.state == "cancel":
            status = "cancelled"
        elif self.state in ("sale", "done"):
            status = "confirmed"
            # Check if delivery picking is done
            if "picking_ids" in self._fields and self.picking_ids:
                done_pickings = self.picking_ids.filtered(lambda p: p.state == "done")
                if done_pickings:
                    status = "delivered"
        else:
            status = "pending_review" if self.dawaio_requires_rx else "placed"

        item_lines = []
        subtotal = 0.0
        for line in self.order_line:
            if line.product_id and line.product_id.default_code == "DAWAIO-DELIVERY":
                continue
            line_price = float(line.price_unit or 0.0)
            line_qty = int(line.product_uom_qty or 0)
            subtotal += line_price * line_qty
            item_lines.append({
                "name": line.name or line.product_id.name,
                "qty": line_qty,
                "unitPrice": line_price,
            })

        delivery_fee = float(self.dawaio_delivery_fee or 0.0)
        total = subtotal + delivery_fee
        placed_dt = self.date_order or self.create_date
        placed_iso = placed_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if placed_dt else ""

        return {
            "ref": self.name,
            "status": status,
            "placedAt": placed_iso,
            "requiresPrescription": bool(self.dawaio_requires_rx),
            "lines": item_lines,
            "subtotal": subtotal,
            "deliveryFee": delivery_fee,
            "total": total,
            "city": self.dawaio_city or self.partner_id.city or "",
            "address": self.dawaio_address or self.partner_id.street or "",
            "recipient": self.partner_id.name or "",
        }
