Dawaio Wallet & Loyalty (Odoo 18)
=================================

Install
-------

Copy ``dawaio_wallet/`` into ``custom_addons``, restart Odoo, open
Apps > Update Apps List, and install **Dawaio Wallet & Loyalty**.
Requires: ``sale``, ``account``, ``loyalty``, ``website_sale``.

Backend (menu: Wallet & Loyalty)
--------------------------------

- **Customer Wallets / Loyalty Points**: balances per customer (read-only, no direct edits).
- **Transactions**: full ledger (type, amount, balance after, order, reference).
- **Operations > Top Up Wallet** (cash desk) / **Adjust Balance** (managers, note required).
- **Configuration > Settings**: Rs. per point (100), point value (1), whole points,
  earn basis (gross / net of wallet), earn on delivery fee, max % payable by points,
  liability account + journal.
- **Customer form**: Wallet / Points / Top-Up buttons. **Quotation**: "Wallet / Points" button.

Website (Odoo eCommerce)
------------------------

- Logged-in customers see their Wallet & Loyalty Points balances on ``/my/home``.
- On ``/shop/cart`` and ``/shop/payment``, customers can apply or remove wallet balance
  and loyalty points.
- Wallet / points discount lines are hidden from the editable cart item list and excluded
  from ``cart_quantity``.

Wallet / points are reserved on the draft order and deducted when the order is confirmed.
Points are credited at confirmation and reversed on cancellation.
