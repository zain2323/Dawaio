from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDawaioWallet(TransactionCase):

    def setUp(self):
        super().setUp()
        self.cfg = self.env["dawaio.wallet.config"].get()
        if not (self.cfg.wallet_program_id and self.cfg.points_program_id):
            self.skipTest("Loyalty programs are not configured.")
        self.partner = self.env["res.partner"].create({"name": "Wallet Test"})
        self.product = self.env["product.product"].create({"name": "Test Item", "type": "consu"})

    def _order(self, amount):
        return self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [(0, 0, {
                "product_id": self.product.id, "product_uom_qty": 1,
                "price_unit": amount, "tax_id": [(5, 0, 0)]})],
        })

    def test_earn_rule(self):
        for amount, expected in ((99, 0), (100, 1), (150, 1), (500, 5), (1000, 10), (1500, 15)):
            self.assertEqual(self._order(amount)._dawaio_compute_points_earned(), expected, amount)

    def test_topup_is_idempotent(self):
        self.partner.dawaio_topup(500, reference="PAY-1", post_accounting=False)
        self.partner.dawaio_topup(500, reference="PAY-1", post_accounting=False)
        self.assertEqual(self.partner.dawaio_wallet_balance, 500)

    def test_no_negative_balance(self):
        with self.assertRaises(UserError):
            self.partner._dawaio_post("wallet", -1, "adjustment", "x")

    def test_confirm_credit_cancel_reverse(self):
        self.partner.dawaio_topup(300, post_accounting=False)
        order = self._order(300)
        order.dawaio_apply_wallet_and_points(wallet_amount=50)
        order.action_confirm()
        self.assertEqual(self.partner.dawaio_wallet_balance, 250)
        self.assertEqual(self.partner.dawaio_points_balance, 3)  # gross basis
        order._dawaio_settle()  # second settle must not double-credit or double-charge
        self.assertEqual(self.partner.dawaio_wallet_balance, 250)
        self.assertEqual(self.partner.dawaio_points_balance, 3)
        order._action_cancel()
        self.assertEqual(self.partner.dawaio_wallet_balance, 300)
        self.assertEqual(self.partner.dawaio_points_balance, 0)

    def test_cannot_overspend_wallet(self):
        order = self._order(300)
        with self.assertRaises(UserError):
            order.dawaio_apply_wallet_and_points(wallet_amount=100)

    def test_cancel_reverses_wallet_redeemed_and_earned_with_ledger(self):
        self.partner.dawaio_topup(300, post_accounting=False)
        self.partner._dawaio_post("points", 10, "adjustment", "Seed points")
        order = self._order(300)
        order.dawaio_apply_wallet_and_points(wallet_amount=50, points=5)
        order.action_confirm()
        self.assertEqual(self.partner.dawaio_wallet_balance, 250)
        self.assertEqual(self.partner.dawaio_points_balance, 8)  # 10 - 5 + 3

        order._action_cancel()
        self.assertEqual(self.partner.dawaio_wallet_balance, 300)
        self.assertEqual(self.partner.dawaio_points_balance, 10)
        self.assertFalse(order.dawaio_settled)
        self.assertEqual(order.dawaio_points_earned, 0)

        History = self.env["loyalty.history"].sudo()
        orig_rows = History.search([
            ("dawaio_order_id", "=", order.id),
            ("dawaio_txn_type", "!=", "reversal"),
        ])
        rev_rows = History.search([
            ("dawaio_order_id", "=", order.id),
            ("dawaio_txn_type", "=", "reversal"),
        ])
        self.assertEqual(len(orig_rows), 3)
        self.assertTrue(all(orig_rows.mapped("dawaio_reversed")))
        self.assertEqual(len(rev_rows), 3)
        self.assertTrue(all(rev_rows.mapped("dawaio_reversed")))

    def test_cancel_reset_draft_and_reconfirm(self):
        self.partner.dawaio_topup(300, post_accounting=False)
        self.partner._dawaio_post("points", 10, "adjustment", "Seed points")
        order = self._order(300)
        order.dawaio_apply_wallet_and_points(wallet_amount=50, points=5)
        order.action_confirm()
        order._action_cancel()
        self.assertEqual(self.partner.dawaio_wallet_balance, 300)
        self.assertEqual(self.partner.dawaio_points_balance, 10)

        order.action_draft()
        order.action_confirm()
        self.assertEqual(self.partner.dawaio_wallet_balance, 250)
        self.assertEqual(self.partner.dawaio_points_balance, 8)
        self.assertTrue(order.dawaio_settled)
        self.assertEqual(order.dawaio_points_earned, 3)

        # Second cancel reverses only the new settlement rows, never earlier reversals
        order._action_cancel()
        self.assertEqual(self.partner.dawaio_wallet_balance, 300)
        self.assertEqual(self.partner.dawaio_points_balance, 10)

    def test_cancel_clamps_points_when_earned_already_spent(self):
        order_earn = self._order(500)
        order_earn.action_confirm()
        self.assertEqual(self.partner.dawaio_points_balance, 5)

        order_spend = self._order(50)
        order_spend.dawaio_apply_wallet_and_points(points=5)
        order_spend.action_confirm()
        self.assertEqual(self.partner.dawaio_points_balance, 0)

        order_earn._action_cancel()
        self.assertEqual(self.partner.dawaio_points_balance, 0)

    def test_wallet_balance_cache_invalidated_on_multiple_topups(self):
        order = self._order(100)
        self.assertEqual(self.partner.dawaio_wallet_balance, 0)
        self.assertEqual(order.dawaio_partner_wallet, 0)

        self.partner.dawaio_topup(500, post_accounting=False)
        self.assertEqual(self.partner.dawaio_wallet_balance, 500)
        self.assertEqual(order.dawaio_partner_wallet, 500)

        self.partner.dawaio_topup(200, post_accounting=False)
        self.assertEqual(self.partner.dawaio_wallet_balance, 700)
        self.assertEqual(order.dawaio_partner_wallet, 700)

    def test_wizard_access_rights(self):
        group_user = self.env.ref("base.group_user")
        group_wallet_user = self.env.ref("dawaio_wallet.group_dawaio_wallet_user")
        group_wallet_manager = self.env.ref("dawaio_wallet.group_dawaio_wallet_manager")
        group_salesman = self.env.ref("sales_team.group_sale_salesman")

        wallet_user = self.env["res.users"].create({
            "name": "Test Wallet User",
            "login": "test_wallet_user_acl@dawaio.local",
            "groups_id": [(6, 0, [group_user.id, group_wallet_user.id])],
        })
        wallet_manager = self.env["res.users"].create({
            "name": "Test Wallet Manager",
            "login": "test_wallet_mgr_acl@dawaio.local",
            "groups_id": [(6, 0, [group_user.id, group_wallet_manager.id])],
        })
        salesperson = self.env["res.users"].create({
            "name": "Test Salesperson",
            "login": "test_salesperson_acl@dawaio.local",
            "groups_id": [(6, 0, [group_user.id, group_salesman.id])],
        })

        order = self._order(300)
        order.user_id = salesperson

        # Wallet User: can create & confirm top-up wizard and apply wizard, blocked on adjust
        topup_wiz = self.env["dawaio.wallet.adjust.wizard"].with_user(wallet_user).create({
            "partner_id": self.partner.id,
            "mode": "topup",
            "amount": 200,
            "post_accounting": False,
        })
        topup_wiz.action_confirm()
        self.assertEqual(self.partner.dawaio_wallet_balance, 200)

        apply_wiz_wu = self.env["dawaio.wallet.apply.wizard"].with_user(wallet_user).create({
            "order_id": order.id,
            "wallet_amount": 50,
        })
        self.assertEqual(apply_wiz_wu.wallet_amount, 50)

        adjust_wiz_wu = self.env["dawaio.wallet.adjust.wizard"].with_user(wallet_user).create({
            "partner_id": self.partner.id,
            "mode": "adjust",
            "account": "points",
            "operation": "add",
            "amount": 10,
            "description": "Unauthorized adjust",
        })
        with self.assertRaises(AccessError):
            adjust_wiz_wu.action_confirm()

        # Wallet Manager: can create & confirm adjust wizard
        adjust_wiz_mgr = self.env["dawaio.wallet.adjust.wizard"].with_user(wallet_manager).create({
            "partner_id": self.partner.id,
            "mode": "adjust",
            "account": "points",
            "operation": "add",
            "amount": 10,
            "description": "Manager bonus",
        })
        adjust_wiz_mgr.action_confirm()
        self.assertEqual(self.partner.dawaio_points_balance, 10)

        # Normal Salesperson: can open and apply Wallet / Points on a quotation
        apply_wiz_sp = self.env["dawaio.wallet.apply.wizard"].with_user(salesperson).create({
            "order_id": order.id,
            "wallet_amount": 50,
            "points": 5,
        })
        apply_wiz_sp.action_apply()
        self.assertEqual(order.dawaio_wallet_used, 50)
        self.assertEqual(order.dawaio_points_used, 5)

    def test_delivery_line_excluded_when_earn_on_delivery_off(self):
        delivery_product = self.env["product.product"].create({
            "name": "Standard Delivery",
            "type": "service",
            "list_price": 100,
        })
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                (0, 0, {
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 100,
                    "tax_id": [(5, 0, 0)],
                }),
                (0, 0, {
                    "product_id": delivery_product.id,
                    "product_uom_qty": 1,
                    "price_unit": 100,
                    "tax_id": [(5, 0, 0)],
                    "is_delivery": True,
                }),
            ],
        })
        self.cfg.earn_on_delivery = False
        self.assertEqual(order._dawaio_compute_points_earned(), 1)
        self.cfg.earn_on_delivery = True
        self.assertEqual(order._dawaio_compute_points_earned(), 2)

    def test_wallet_and_points_lines_hidden_from_website_cart(self):
        self.partner.dawaio_topup(300, post_accounting=False)
        self.partner._dawaio_post("points", 10, "adjustment", "Seed points")
        order = self._order(300)
        self.assertEqual(order.cart_quantity, 1)
        order.dawaio_apply_wallet_and_points(wallet_amount=50, points=5)
        discount_lines = order._dawaio_discount_lines()
        self.assertEqual(len(discount_lines), 2)
        for line in discount_lines:
            self.assertFalse(line._show_in_cart())
        self.assertEqual(order.cart_quantity, 1)
        self.assertFalse(any(line in order.website_order_line for line in discount_lines))
