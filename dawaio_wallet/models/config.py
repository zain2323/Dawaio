import math

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_round


class DawaioWalletConfig(models.Model):
    _name = "dawaio.wallet.config"
    _description = "Wallet & Loyalty Settings"

    name = fields.Char(default="Wallet & Loyalty Settings", required=True)

    # Storage containers (reused Odoo models)
    wallet_program_id = fields.Many2one(
        "loyalty.program", string="eWallet Program",
        domain=[("program_type", "=", "ewallet")],
    )
    points_program_id = fields.Many2one(
        "loyalty.program", string="Loyalty Points Program",
        domain=[("program_type", "=", "loyalty")],
    )
    wallet_product_id = fields.Many2one(
        "product.product", string="Wallet Payment Product",
        help="Negative order line used when a customer pays with wallet money.",
    )
    points_product_id = fields.Many2one(
        "product.product", string="Points Discount Product",
        help="Negative order line used when a customer redeems points.",
    )

    # Rules
    rs_per_point_earned = fields.Float(
        string="Rs. spent per 1 point earned", default=100.0,
        help="100 means: Rs. 100 spent = 1 point.",
    )
    point_value = fields.Float(
        string="Rs. value of 1 point", default=1.0,
        help="1 means: 1 point = Rs. 1 discount.",
    )
    whole_points = fields.Boolean(
        string="Whole-number points only", default=True,
        help="Rs. 150 earns 1 point instead of 1.5.",
    )
    earn_basis = fields.Selection(
        [("gross", "Full order amount (before wallet / points used)"),
         ("net", "Only the amount paid after wallet / points")],
        string="Points are earned on", default="gross", required=True,
    )
    earn_on_delivery = fields.Boolean(
        string="Earn points on delivery fee", default=False,
    )
    max_points_redeem_percent = fields.Float(
        string="Max % of an order payable with points", default=100.0,
    )

    # Accounting
    liability_account_id = fields.Many2one(
        "account.account", string="Wallet Liability Account",
        domain=[("account_type", "=", "liability_current")],
        help="Top-ups are credited here. Wallet payments on invoices debit it.",
    )
    topup_journal_id = fields.Many2one(
        "account.journal", string="Top-up Journal (Cash / Bank)",
        domain=[("type", "in", ("bank", "cash"))],
    )

    @api.constrains("rs_per_point_earned", "point_value", "max_points_redeem_percent")
    def _check_rules(self):
        for cfg in self:
            if cfg.rs_per_point_earned <= 0 or cfg.point_value <= 0:
                raise ValidationError(_("Earn rate and point value must be greater than zero."))
            if not 0 <= cfg.max_points_redeem_percent <= 100:
                raise ValidationError(_("Max points percentage must be between 0 and 100."))

    def write(self, vals):
        res = super().write(vals)
        if "liability_account_id" in vals or "wallet_product_id" in vals:
            for cfg in self:
                if cfg.liability_account_id and cfg.wallet_product_id:
                    cfg.wallet_product_id.sudo().property_account_income_id = cfg.liability_account_id
        return res

    @api.model
    def get(self):
        cfg = self.sudo().search([], limit=1)
        if not cfg:
            cfg = self.sudo().create({})
        return cfg

    def _get_program(self, kind):
        self.ensure_one()
        program = self.wallet_program_id if kind == "wallet" else self.points_program_id
        if not program:
            raise UserError(_(
                "Wallet & Loyalty is not fully configured: please select the %s program "
                "in Wallet & Loyalty > Configuration > Settings.",
                _("eWallet") if kind == "wallet" else _("Loyalty Points"),
            ))
        return program

    def _round_points(self, value):
        self.ensure_one()
        value = max(value or 0.0, 0.0)
        if self.whole_points:
            return float(math.floor(value + 1e-9))
        return float_round(value, precision_digits=2, rounding_method="DOWN")

    def _points_for_amount(self, amount):
        """Points earned for an (already prepared) amount in Rs."""
        self.ensure_one()
        if amount <= 0 or self.rs_per_point_earned <= 0:
            return 0.0
        return self._round_points(amount / self.rs_per_point_earned)
