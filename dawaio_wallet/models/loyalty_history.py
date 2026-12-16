from odoo import _, api, fields, models

TXN_TYPES = [
    ("topup", "Wallet top-up"),
    ("wallet_spend", "Wallet payment"),
    ("points_earn", "Points earned"),
    ("points_redeem", "Points redeemed"),
    ("adjustment", "Manual adjustment"),
    ("reversal", "Reversal"),
]


class LoyaltyHistory(models.Model):
    """Odoo's ledger table, extended with the data we need for auditing."""
    _inherit = "loyalty.history"

    dawaio_txn_type = fields.Selection(TXN_TYPES, string="Type", index=True)
    dawaio_order_id = fields.Many2one(
        "sale.order", string="Sale Order", index=True, ondelete="set null",
    )
    dawaio_reference = fields.Char(string="External Reference", index=True)
    dawaio_reversed = fields.Boolean(string="Reversed", default=False, index=True)
    dawaio_balance_after = fields.Float(string="Balance After", digits=(16, 2))
    dawaio_move_id = fields.Many2one("account.move", string="Journal Entry", ondelete="set null")
    dawaio_partner_id = fields.Many2one(
        "res.partner", string="Customer", related="card_id.partner_id", store=True, index=True,
    )
    dawaio_program_id = fields.Many2one(
        "loyalty.program", string="Account", related="card_id.program_id", store=True,
    )
    dawaio_amount = fields.Float(
        string="Amount", compute="_compute_dawaio_amount", store=True, digits=(16, 2),
        help="Positive = added, negative = spent.",
    )

    @api.depends("issued", "used")
    def _compute_dawaio_amount(self):
        for rec in self:
            rec.dawaio_amount = (rec.issued or 0.0) - (rec.used or 0.0)


class LoyaltyCard(models.Model):
    _inherit = "loyalty.card"

    def action_dawaio_history(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Transactions"),
            "res_model": "loyalty.history",
            "view_mode": "list,form",
            "views": [
                (self.env.ref("dawaio_wallet.view_dawaio_history_list").id, "list"),
                (self.env.ref("dawaio_wallet.view_dawaio_history_form").id, "form"),
            ],
            "domain": [("card_id", "=", self.id)],
        }
