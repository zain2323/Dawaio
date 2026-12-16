from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class WalletAdjustWizard(models.TransientModel):
    _name = "dawaio.wallet.adjust.wizard"
    _description = "Wallet Top-up / Balance Adjustment"

    partner_id = fields.Many2one("res.partner", string="Customer", required=True)
    mode = fields.Selection(
        [("topup", "Top-up"), ("adjust", "Adjustment")], default="topup", required=True)
    account = fields.Selection(
        [("wallet", "Wallet (Rs.)"), ("points", "Loyalty Points")], default="wallet", required=True)
    operation = fields.Selection(
        [("add", "Add"), ("deduct", "Deduct")], default="add", required=True)
    amount = fields.Float(string="Amount", required=True, digits=(16, 2))
    description = fields.Char(string="Note")
    reference = fields.Char(string="Receipt / Payment Reference")
    post_accounting = fields.Boolean(string="Create accounting entry", default=True)
    current_balance = fields.Float(compute="_compute_current", digits=(16, 2))
    accounting_ready = fields.Boolean(compute="_compute_current")

    @api.depends("partner_id", "account")
    def _compute_current(self):
        cfg = self.env["dawaio.wallet.config"].get()
        for wiz in self:
            wiz.accounting_ready = bool(cfg.liability_account_id and cfg.topup_journal_id)
            partner = wiz.partner_id
            if not partner:
                wiz.current_balance = 0.0
            else:
                wiz.current_balance = (
                    partner.dawaio_wallet_balance if wiz.account == "wallet"
                    else partner.dawaio_points_balance)

    def action_confirm(self):
        self.ensure_one()
        if self.amount <= 0:
            raise UserError(_("Amount must be greater than zero."))
        partner = self.partner_id
        if self.mode == "topup":
            partner.dawaio_topup(
                self.amount, self.description, reference=self.reference or None,
                post_accounting=self.post_accounting and self.accounting_ready)
            message = _("Added Rs. %.2f to %s's wallet.", self.amount, partner.display_name)
        else:
            if not self.env.user.has_group("dawaio_wallet.group_dawaio_wallet_manager"):
                raise AccessError(_("Only Wallet Managers can adjust balances."))
            if not self.description:
                raise UserError(_("Please write a note explaining the adjustment."))
            sign = 1 if self.operation == "add" else -1
            partner._dawaio_post(
                self.account, sign * self.amount, "adjustment",
                _("Manual adjustment: %s", self.description),
                reference=self.reference or None)
            message = _("Balance adjusted for %s.", partner.display_name)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("Done"), "message": message, "type": "success",
                       "next": {"type": "ir.actions.act_window_close"}},
        }
