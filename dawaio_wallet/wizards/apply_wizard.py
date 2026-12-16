from odoo import _, api, fields, models


class WalletApplyWizard(models.TransientModel):
    _name = "dawaio.wallet.apply.wizard"
    _description = "Apply Wallet / Points on Order"

    order_id = fields.Many2one("sale.order", required=True, readonly=True)
    partner_id = fields.Many2one(related="order_id.partner_id")
    currency_id = fields.Many2one(related="order_id.currency_id")
    order_amount = fields.Monetary(compute="_compute_info", currency_field="currency_id")
    wallet_available = fields.Float(compute="_compute_info", digits=(16, 2))
    points_available = fields.Float(compute="_compute_info", digits=(16, 2))
    point_value = fields.Float(compute="_compute_info")
    wallet_amount = fields.Monetary(string="Pay from wallet", currency_field="currency_id")
    points = fields.Float(string="Points to redeem", digits=(16, 2))
    points_discount = fields.Monetary(compute="_compute_info", currency_field="currency_id")

    @api.depends("order_id", "points")
    def _compute_info(self):
        cfg = self.env["dawaio.wallet.config"].get()
        for wiz in self:
            order = wiz.order_id
            wiz.point_value = cfg.point_value
            wiz.points_discount = (wiz.points or 0.0) * cfg.point_value
            if order:
                partner = order.partner_id
                wiz.order_amount = order._dawaio_base_amount()
                wiz.wallet_available = partner._dawaio_available("wallet", exclude_order=order)
                wiz.points_available = partner._dawaio_available("points", exclude_order=order)
            else:
                wiz.order_amount = wiz.wallet_available = wiz.points_available = 0.0

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        order = self.env["sale.order"].browse(res.get("order_id"))
        if order:
            res.setdefault("wallet_amount", order.dawaio_wallet_used)
            res.setdefault("points", order.dawaio_points_used)
        return res

    def action_apply(self):
        self.ensure_one()
        self.order_id.dawaio_apply_wallet_and_points(self.wallet_amount, self.points)
        return {"type": "ir.actions.act_window_close"}

    def action_remove(self):
        self.ensure_one()
        self.order_id._dawaio_remove_redemption()
        return {"type": "ir.actions.act_window_close"}
