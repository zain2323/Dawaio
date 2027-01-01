from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    dw_prescription_count = fields.Integer(
        string="Prescriptions",
        compute="_compute_dw_prescription_info",
    )
    dw_has_prescription_products = fields.Boolean(
        string="Has Prescription Products",
        compute="_compute_dw_prescription_info",
    )
    dw_prescription_line_ids = fields.One2many(
        comodel_name="sale.order.line",
        compute="_compute_dw_prescription_info",
        string="Prescription Order Lines",
    )

    def _dw_sync_delivery_fee(self):
        """Keep the website cart's delivery fee as a visible order line."""
        DeliveryProduct = self.env["product.product"].sudo()
        delivery_product = DeliveryProduct.search(
            [("default_code", "=", "DAWAIO-WEBSITE-DELIVERY")], limit=1
        )
        if not delivery_product:
            delivery_product = DeliveryProduct.create({
                "name": "Delivery Charges",
                "default_code": "DAWAIO-WEBSITE-DELIVERY",
                "type": "service",
                "list_price": 0.0,
                "sale_ok": True,
                "purchase_ok": False,
                "taxes_id": [(5, 0, 0)],
            })

        for order in self.sudo().filtered(lambda rec: rec.state in ("draft", "sent")):
            fee_lines = order.order_line.filtered(
                lambda line: line.product_id == delivery_product
            )
            item_subtotal = sum(
                order.order_line.filtered(
                    lambda line: not line.display_type
                    and line.product_id != delivery_product
                ).mapped("price_subtotal")
            )
            city = (order.partner_shipping_id.city or order.partner_id.city or "").strip()
            if city.casefold() == "karachi":
                fee = 0.0 if item_subtotal >= 5000 else 300.0
            else:
                fee = 500.0 if city else 0.0

            if fee:
                line_vals = {
                    "product_id": delivery_product.id,
                    "name": f"Delivery Charges ({city})",
                    "product_uom_qty": 1,
                    "price_unit": fee,
                    "tax_id": [(5, 0, 0)],
                }
                if fee_lines:
                    fee_lines[:1].write(line_vals)
                    fee_lines[1:].unlink()
                else:
                    order.order_line.create({"order_id": order.id, **line_vals})
            elif fee_lines:
                fee_lines.unlink()

    @api.depends(
        "order_line",
        "order_line.prescription_required",
        "order_line.prescription_attachment_id",
    )
    def _compute_dw_prescription_info(self):
        for order in self:
            rx_lines = order.order_line.filtered(
                lambda l: not l.display_type
                and (l.prescription_required or l.prescription_attachment_id)
            )
            order.dw_prescription_line_ids = rx_lines
            order.dw_has_prescription_products = bool(rx_lines)
            order.dw_prescription_count = len(
                rx_lines.mapped("prescription_attachment_id")
            )

    def _dw_missing_prescription_lines(self):
        """Return website order lines that require a prescription but have none attached."""
        self.ensure_one()
        return self.website_order_line.filtered(
            lambda l: l.product_id
            and l.product_id.prescription_required
            and not l.prescription_attachment_id
        )

    def _is_cart_ready(self):
        if not super()._is_cart_ready():
            return False
        if self._dw_missing_prescription_lines():
            return False
        return True

    def _dw_get_verified_prescription(self):
        """Return the server-verified prescription attachment passed via context, if valid for this order."""
        att_id = self.env.context.get("_dw_verified_prescription_id")
        if not att_id:
            return self.env["ir.attachment"]
        att = self.env["ir.attachment"].sudo().browse(int(att_id)).exists()
        if (
            att
            and not att.public
            and att.res_model == "sale.order"
            and att.res_id == self.id
        ):
            return att
        return self.env["ir.attachment"]

    def _cart_update(self, product_id, line_id=None, add_qty=0, set_qty=0, **kwargs):
        """Enforce backend prescription validation for all cart entry points."""
        self.ensure_one()
        # Never trust any prescription attachment id supplied through untrusted kwargs.
        kwargs.pop("prescription_attachment_id", None)

        product = self.env["product.product"].sudo().browse(int(product_id)).exists() if product_id else self.env["product.product"]
        verified_att = self._dw_get_verified_prescription()

        if product and product.prescription_required:
            if line_id is not False:
                existing_line = self._cart_find_product_line(
                    int(product_id), line_id, **kwargs
                )[:1]
            else:
                existing_line = self.env["sale.order.line"]

            # Compute target quantity using the exact same rules as website_sale.
            try:
                parsed_add = int(add_qty) if add_qty else 0
            except (TypeError, ValueError):
                parsed_add = 1
            try:
                parsed_set = int(set_qty) if set_qty else 0
            except (TypeError, ValueError):
                parsed_set = 0

            if parsed_set:
                target_qty = parsed_set
            elif add_qty is not None:
                target_qty = (
                    existing_line.product_uom_qty + parsed_add
                    if existing_line
                    else parsed_add
                )
            else:
                target_qty = 0

            if target_qty > 0:
                has_existing_rx = bool(
                    existing_line
                    and existing_line.prescription_attachment_id
                    and existing_line.prescription_attachment_id.exists()
                )
                if not verified_att and not has_existing_rx:
                    raise UserError(
                        _(
                            "A valid prescription must be uploaded before adding '%s' to your cart.",
                            product.display_name,
                        )
                    )

        res = super()._cart_update(
            product_id, line_id=line_id, add_qty=add_qty, set_qty=set_qty, **kwargs
        )

        self._dw_sync_delivery_fee()

        # Link the server-verified prescription attachment to the created/updated order line.
        if verified_att and res.get("line_id"):
            line = self.env["sale.order.line"].sudo().browse(res["line_id"]).exists()
            if line and line.order_id.id == self.id:
                old_att = line.prescription_attachment_id
                line.write({"prescription_attachment_id": verified_att.id})
                if (
                    old_att
                    and old_att != verified_att
                    and self.state == "draft"
                    and not self.env["sale.order.line"].sudo().search_count([
                        ("prescription_attachment_id", "=", old_att.id),
                    ])
                ):
                    old_att.sudo().unlink()

        return res

    def action_dw_view_prescriptions(self):
        """Open all uploaded prescription attachments associated with this sales order."""
        self.ensure_one()
        att_ids = self.order_line.mapped("prescription_attachment_id").ids
        action = {
            "type": "ir.actions.act_window",
            "name": _("Prescriptions - %s", self.name),
            "res_model": "ir.attachment",
            "view_mode": "kanban,list,form",
            "domain": [("id", "in", att_ids)],
            "context": {
                "default_res_model": "sale.order",
                "default_res_id": self.id,
                "create": False,
            },
        }
        return action


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    prescription_required = fields.Boolean(
        string="Prescription Required",
        related="product_id.prescription_required",
        readonly=True,
    )
    prescription_attachment_id = fields.Many2one(
        comodel_name="ir.attachment",
        string="Prescription",
        copy=False,
        ondelete="set null",
        help="Customer-uploaded prescription file for this product line.",
    )
    prescription_filename = fields.Char(
        string="Prescription File",
        related="prescription_attachment_id.name",
        readonly=True,
    )

    def write(self, vals):
        res = super().write(vals)
        # Keep prescription attachments attached to the active order when cart lines are merged.
        if "order_id" in vals:
            for line in self.sudo():
                if line.prescription_attachment_id and line.order_id:
                    line.prescription_attachment_id.write({
                        "res_model": "sale.order",
                        "res_id": line.order_id.id,
                    })
        return res

    def unlink(self):
        # Clean up orphaned prescription attachments only when removing lines from a draft cart.
        candidate_atts = self.sudo().filtered(
            lambda l: l.order_id.state == "draft" and l.prescription_attachment_id
        ).mapped("prescription_attachment_id")
        res = super().unlink()
        if candidate_atts:
            for att in candidate_atts.exists():
                still_used = self.env["sale.order.line"].sudo().search_count([
                    ("prescription_attachment_id", "=", att.id),
                ])
                if not still_used:
                    att.unlink()
        return res

    def action_dw_open_prescription(self):
        """Open the uploaded prescription in a new browser tab for viewing."""
        self.ensure_one()
        if not self.prescription_attachment_id:
            raise UserError(_("No prescription is attached to this order line."))
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self.prescription_attachment_id.id}?download=false",
            "target": "new",
        }

    def action_dw_download_prescription(self):
        """Download the uploaded prescription file."""
        self.ensure_one()
        if not self.prescription_attachment_id:
            raise UserError(_("No prescription is attached to this order line."))
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self.prescription_attachment_id.id}?download=true",
            "target": "self",
        }
