from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_round


class ResPartner(models.Model):
    _inherit = "res.partner"

    dawaio_wallet_balance = fields.Float(
        string="Wallet Balance (Rs.)", compute="_compute_dawaio_balances", digits=(16, 2),
    )
    dawaio_points_balance = fields.Float(
        string="Loyalty Points", compute="_compute_dawaio_balances", digits=(16, 2),
    )

    # ------------------------------------------------------------------ display
    def _compute_dawaio_balances(self):
        cfg = self.env["dawaio.wallet.config"].get()
        programs = (cfg.wallet_program_id | cfg.points_program_id)
        balances = {}
        if programs and self.ids:
            cards = self.env["loyalty.card"].sudo().search([
                ("partner_id", "in", self.ids), ("program_id", "in", programs.ids),
            ])
            for card in cards:
                balances[(card.partner_id.id, card.program_id.id)] = card.points
        for partner in self:
            partner.dawaio_wallet_balance = balances.get(
                (partner.id, cfg.wallet_program_id.id), 0.0)
            partner.dawaio_points_balance = balances.get(
                (partner.id, cfg.points_program_id.id), 0.0)

    # ------------------------------------------------------------------ helpers
    def _dawaio_card(self, kind, create=False):
        self.ensure_one()
        program = self.env["dawaio.wallet.config"].get()._get_program(kind)
        Card = self.env["loyalty.card"].sudo()
        card = Card.search([
            ("partner_id", "=", self.id), ("program_id", "=", program.id),
        ], limit=1)
        if not card and create:
            card = Card.create({
                "partner_id": self.id, "program_id": program.id, "points": 0.0,
            })
        return card

    def _dawaio_balance(self, kind, lock=False):
        self.ensure_one()
        card = self._dawaio_card(kind)
        if not card:
            return 0.0
        if lock:
            self.env.cr.execute("SELECT id FROM loyalty_card WHERE id = %s FOR UPDATE", (card.id,))
            card.invalidate_recordset(["points"])
        return card.points

    def _dawaio_reserved(self, kind, exclude_order=None):
        """Amount already promised to draft / sent orders but not yet deducted."""
        self.ensure_one()
        field = "dawaio_wallet_used" if kind == "wallet" else "dawaio_points_used"
        domain = [
            ("partner_id", "=", self.id),
            ("state", "in", ("draft", "sent")),
            (field, ">", 0),
        ]
        if exclude_order:
            domain.append(("id", "!=", exclude_order.id))
        orders = self.env["sale.order"].sudo().search(domain)
        return sum(orders.mapped(field))

    def _dawaio_available(self, kind, exclude_order=None):
        self.ensure_one()
        return max(self._dawaio_balance(kind) - self._dawaio_reserved(kind, exclude_order), 0.0)

    # ------------------------------------------------------------------ ledger
    def _dawaio_post(self, kind, amount, txn_type, description, order=None,
                     reference=None, clamp=False, is_reversal=False):
        """The ONLY place that changes a balance. Returns (history, created).

        * row-locks the card, so two requests cannot both spend the same money
        * refuses to go below zero (unless clamp=True, used for reversals)
        * is idempotent per `reference` and per (order, txn_type)
        """
        self.ensure_one()
        amount = float_round(amount, precision_digits=2)
        History = self.env["loyalty.history"].sudo()
        if not amount:
            return History, False

        if reference:
            dup = History.search([
                ("dawaio_reference", "=", reference), ("dawaio_txn_type", "=", txn_type),
            ], limit=1)
            if dup:
                return dup, False
        if order and not is_reversal:
            dup = History.search([
                ("dawaio_order_id", "=", order.id), ("dawaio_txn_type", "=", txn_type),
                ("dawaio_reversed", "=", False),
            ], limit=1)
            if dup:
                return dup, False

        card = self._dawaio_card(kind, create=True)
        self.env.cr.execute("SELECT id FROM loyalty_card WHERE id = %s FOR UPDATE", (card.id,))
        card.invalidate_recordset(["points"])

        new_balance = float_round(card.points + amount, precision_digits=2)
        if float_compare(new_balance, 0.0, precision_digits=2) < 0:
            if clamp:
                amount = -card.points
                new_balance = 0.0
            else:
                raise UserError(_(
                    "Insufficient %(what)s balance for %(partner)s: available %(bal).2f, required %(req).2f.",
                    what=_("wallet") if kind == "wallet" else _("loyalty points"),
                    partner=self.display_name, bal=card.points, req=-amount,
                ))
        if not amount:
            return History, False

        card.sudo().write({"points": new_balance})
        vals = {
            "card_id": card.id,
            "description": description,
            "issued": max(amount, 0.0),
            "used": max(-amount, 0.0),
            "dawaio_txn_type": txn_type,
            "dawaio_order_id": order.id if order else False,
            "dawaio_reference": reference or False,
            "dawaio_reversed": is_reversal,
            "dawaio_balance_after": new_balance,
        }
        history = History.create(vals)
        self.invalidate_recordset(["dawaio_wallet_balance", "dawaio_points_balance"])
        self.env["sale.order"].invalidate_model(["dawaio_partner_wallet", "dawaio_partner_points"])
        return history, True

    def dawaio_topup(self, amount, description=None, reference=None, post_accounting=True):
        """Add money to the customer's wallet (cash desk or verified online payment)."""
        self.ensure_one()
        if amount <= 0:
            raise UserError(_("Top-up amount must be greater than zero."))
        history, created = self._dawaio_post(
            "wallet", amount, "topup", description or _("Wallet top-up"), reference=reference,
        )
        if created and post_accounting:
            move = self._dawaio_create_topup_move(amount, reference or history.description)
            if move:
                history.dawaio_move_id = move
        return history

    def _dawaio_create_topup_move(self, amount, ref):
        """Dr Cash/Bank, Cr Wallet Liability. Skipped if accounting is not configured."""
        self.ensure_one()
        cfg = self.env["dawaio.wallet.config"].get()
        journal, liability = cfg.topup_journal_id, cfg.liability_account_id
        if not (journal and liability and journal.default_account_id):
            return False
        label = _("Wallet top-up %s", ref or "")
        move = self.env["account.move"].sudo().create({
            "move_type": "entry",
            "journal_id": journal.id,
            "date": fields.Date.context_today(self),
            "ref": label,
            "line_ids": [
                (0, 0, {"account_id": journal.default_account_id.id, "partner_id": self.id,
                        "name": label, "debit": amount, "credit": 0.0}),
                (0, 0, {"account_id": liability.id, "partner_id": self.id,
                        "name": label, "debit": 0.0, "credit": amount}),
            ],
        })
        move.action_post()
        return move

    # ------------------------------------------------------------------ actions
    def _dawaio_open_adjust(self, mode):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "dawaio_wallet.action_wallet_topup" if mode == "topup"
            else "dawaio_wallet.action_wallet_adjust")
        action["context"] = {"default_partner_id": self.id, "default_mode": mode}
        return action

    def action_dawaio_topup(self):
        return self._dawaio_open_adjust("topup")

    def action_dawaio_adjust(self):
        return self._dawaio_open_adjust("adjust")

    def _dawaio_open_card(self, kind):
        self.ensure_one()
        card = self._dawaio_card(kind, create=True)
        return card.action_dawaio_history()

    def action_dawaio_open_wallet(self):
        return self._dawaio_open_card("wallet")

    def action_dawaio_open_points(self):
        return self._dawaio_open_card("points")
