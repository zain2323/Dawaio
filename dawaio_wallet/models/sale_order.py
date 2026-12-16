from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_round


class SaleOrder(models.Model):
    _inherit = "sale.order"

    dawaio_wallet_used = fields.Monetary(
        string="Wallet Used", currency_field="currency_id", copy=False, readonly=True)
    dawaio_points_used = fields.Float(
        string="Points Redeemed", copy=False, readonly=True, digits=(16, 2))
    dawaio_points_discount = fields.Monetary(
        string="Points Discount", currency_field="currency_id", copy=False, readonly=True)
    dawaio_points_earned = fields.Float(
        string="Points Earned", copy=False, readonly=True, digits=(16, 2))
    dawaio_settled = fields.Boolean(
        string="Wallet / Points Settled", copy=False, readonly=True)
    dawaio_partner_wallet = fields.Float(
        string="Customer Wallet Balance", related="partner_id.dawaio_wallet_balance")
    dawaio_partner_points = fields.Float(
        string="Customer Points Balance", related="partner_id.dawaio_points_balance")

    # ------------------------------------------------------------ helpers
    def _dawaio_cfg(self):
        return self.env["dawaio.wallet.config"].get()

    def _dawaio_discount_products(self):
        cfg = self._dawaio_cfg()
        return cfg.wallet_product_id | cfg.points_product_id

    def _dawaio_discount_lines(self):
        products = self._dawaio_discount_products()
        return self.order_line.filtered(lambda l: l.product_id and l.product_id in products)

    def _dawaio_base_amount(self):
        """Order value before wallet / points discounts (taxes included)."""
        self.ensure_one()
        discount_lines = self._dawaio_discount_lines()
        return sum(
            l.price_total for l in self.order_line
            if not l.display_type and l not in discount_lines
        )

    # ------------------------------------------------------------ apply / remove
    def _dawaio_remove_redemption(self):
        for order in self:
            order._dawaio_discount_lines().unlink()
            order.write({
                "dawaio_wallet_used": 0.0,
                "dawaio_points_used": 0.0,
                "dawaio_points_discount": 0.0,
            })

    def dawaio_apply_wallet_and_points(self, wallet_amount=0.0, points=0.0):
        """Put wallet / points payment lines on a draft order (nothing is deducted yet)."""
        self.ensure_one()
        if self.state not in ("draft", "sent"):
            raise UserError(_("Wallet / points can only be applied on quotations."))
        cfg = self._dawaio_cfg()
        partner = self.partner_id
        wallet_amount = float_round(max(wallet_amount or 0.0, 0.0), precision_digits=2)
        points = cfg._round_points(points or 0.0)

        self._dawaio_remove_redemption()
        if not wallet_amount and not points:
            return 0.0, 0.0

        if not cfg.wallet_product_id or not cfg.points_product_id:
            raise UserError(_("Wallet / points products are not configured."))
        base = self._dawaio_base_amount()
        points_amount = float_round(points * cfg.point_value, precision_digits=2)

        if points_amount > base * cfg.max_points_redeem_percent / 100.0 + 0.005:
            raise UserError(_("Points can pay at most %s%% of an order.", cfg.max_points_redeem_percent))
        if wallet_amount + points_amount > base + 0.005:
            raise UserError(_(
                "Wallet + points (%.2f) cannot exceed the order total (%.2f).",
                wallet_amount + points_amount, base))
        if wallet_amount > partner._dawaio_available("wallet", exclude_order=self) + 0.005:
            raise UserError(_(
                "Insufficient wallet balance. Available: %.2f",
                partner._dawaio_available("wallet", exclude_order=self)))
        if points > partner._dawaio_available("points", exclude_order=self) + 0.005:
            raise UserError(_(
                "Insufficient loyalty points. Available: %.2f",
                partner._dawaio_available("points", exclude_order=self)))

        lines = []
        if wallet_amount:
            lines.append((0, 0, {
                "product_id": cfg.wallet_product_id.id,
                "name": _("Wallet payment"),
                "product_uom_qty": 1.0, "price_unit": -wallet_amount, "tax_id": [(5, 0, 0)],
            }))
        if points_amount:
            lines.append((0, 0, {
                "product_id": cfg.points_product_id.id,
                "name": _("Loyalty points redeemed (%s points)", points),
                "product_uom_qty": 1.0, "price_unit": -points_amount, "tax_id": [(5, 0, 0)],
            }))
        self.write({
            "order_line": lines,
            "dawaio_wallet_used": wallet_amount,
            "dawaio_points_used": points,
            "dawaio_points_discount": points_amount,
        })
        return wallet_amount, points

    # ------------------------------------------------------------ earn rule
    def _dawaio_compute_points_earned(self):
        self.ensure_one()
        cfg = self._dawaio_cfg()
        discount_lines = self._dawaio_discount_lines()
        base = 0.0
        for line in self.order_line:
            if line.display_type or not line.product_id or line in discount_lines:
                continue
            if not cfg.earn_on_delivery and (
                getattr(line, "is_delivery", False)
                or line.product_id.default_code == "DAWAIO-DELIVERY"
            ):
                continue
            base += line.price_total
        if cfg.earn_basis == "net":
            base -= (self.dawaio_wallet_used + self.dawaio_points_discount)
        return cfg._points_for_amount(base)

    # ------------------------------------------------------------ confirm / cancel
    def _dawaio_check_before_confirm(self):
        self.ensure_one()
        if self.dawaio_settled:
            return
        cfg = self._dawaio_cfg()
        lines = self._dawaio_discount_lines()
        wallet_lines = -sum(lines.filtered(lambda l: l.product_id == cfg.wallet_product_id).mapped("price_total"))
        points_lines = -sum(lines.filtered(lambda l: l.product_id == cfg.points_product_id).mapped("price_total"))
        if (abs(wallet_lines - self.dawaio_wallet_used) > 0.01
                or abs(points_lines - self.dawaio_points_discount) > 0.01):
            raise UserError(_(
                "The wallet / points lines on %s were changed manually. "
                "Use the 'Wallet / Points' button to apply them again.", self.name))
        if self.dawaio_wallet_used or self.dawaio_points_used:
            if self.dawaio_wallet_used + self.dawaio_points_discount > self._dawaio_base_amount() + 0.005:
                raise UserError(_("Wallet + points exceed the order total on %s.", self.name))
            partner = self.partner_id
            if float_compare(partner._dawaio_balance("wallet", lock=True), self.dawaio_wallet_used,
                             precision_digits=2) < 0:
                raise UserError(_("Insufficient wallet balance to confirm %s.", self.name))
            if float_compare(partner._dawaio_balance("points", lock=True), self.dawaio_points_used,
                             precision_digits=2) < 0:
                raise UserError(_("Insufficient loyalty points to confirm %s.", self.name))

    def _dawaio_settle(self):
        for order in self:
            if order.dawaio_settled:
                continue
            partner = order.partner_id
            if order.dawaio_wallet_used:
                partner._dawaio_post(
                    "wallet", -order.dawaio_wallet_used, "wallet_spend",
                    _("Paid order %s", order.name), order=order)
            if order.dawaio_points_used:
                partner._dawaio_post(
                    "points", -order.dawaio_points_used, "points_redeem",
                    _("Redeemed on order %s", order.name), order=order)
            earned = order._dawaio_compute_points_earned()
            if earned > 0:
                partner._dawaio_post(
                    "points", earned, "points_earn",
                    _("Earned on order %s", order.name), order=order)
            order.write({"dawaio_settled": True, "dawaio_points_earned": earned})

    def _dawaio_reverse_settlement(self):
        cfg = self._dawaio_cfg()
        History = self.env["loyalty.history"].sudo()
        for order in self.filtered("dawaio_settled"):
            rows = History.search([
                ("dawaio_order_id", "=", order.id),
                ("dawaio_reversed", "=", False),
                ("dawaio_txn_type", "!=", "reversal"),
            ], order="id asc")
            for row in rows:
                kind = "wallet" if row.card_id.program_id == cfg.wallet_program_id else "points"
                amount = -((row.issued or 0.0) - (row.used or 0.0))
                row.card_id.partner_id._dawaio_post(
                    kind, amount, "reversal",
                    _("Reversal for cancelled order %s", order.name),
                    order=order, clamp=amount < 0, is_reversal=True)
                row.dawaio_reversed = True
            order.write({"dawaio_settled": False, "dawaio_points_earned": 0.0})

    def action_confirm(self):
        for order in self:
            order._dawaio_check_before_confirm()
        res = super().action_confirm()
        self._dawaio_settle()
        return res

    def _action_cancel(self):
        res = super()._action_cancel()
        self._dawaio_reverse_settlement()
        return res

    def action_dawaio_open_apply_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Wallet / Points"),
            "res_model": "dawaio.wallet.apply.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    def _cart_update(self, product_id, line_id=None, add_qty=0, set_qty=0, **kwargs):
        res = super()._cart_update(
            product_id, line_id=line_id, add_qty=add_qty, set_qty=set_qty, **kwargs
        )
        if self.dawaio_wallet_used or self.dawaio_points_used:
            if (
                not self.website_order_line
                or self.dawaio_wallet_used + self.dawaio_points_discount
                > self._dawaio_base_amount() + 0.005
            ):
                self._dawaio_remove_redemption()
        return res


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _show_in_cart(self):
        self.ensure_one()
        if self.product_id and self.product_id in self.order_id._dawaio_discount_products():
            return False
        return super()._show_in_cart()
