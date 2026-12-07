import re
from odoo import api, fields, models


def normalize_pk_phone(raw_phone: str) -> str:
    """
    Normalize a Pakistani phone number to standard 03XXXXXXXXX format
    (or stripped digits if non-standard) so customers are uniquely matched by phone.
    """
    if not raw_phone:
        return ""
    digits = re.sub(r"[^\d+]", "", str(raw_phone).strip())
    if digits.startswith("+92"):
        digits = "0" + digits[3:]
    elif digits.startswith("0092"):
        digits = "0" + digits[4:]
    elif digits.startswith("92") and len(digits) == 12:
        digits = "0" + digits[2:]
    elif digits.startswith("3") and len(digits) == 10:
        digits = "0" + digits
    return digits


class ResPartner(models.Model):
    _inherit = "res.partner"

    is_dawaio_customer = fields.Boolean(
        string="Dawaio Website Customer",
        default=False,
        index=True,
        help="True if this customer was created or synced from the Dawaio website.",
    )

    @api.model
    def find_or_create_dawaio_customer(self, name: str, phone: str, city: str = "", address: str = ""):
        """
        Find an existing customer uniquely identified by phone number,
        or create a new customer in Odoo if none exists.
        """
        norm_phone = normalize_pk_phone(phone)
        if not norm_phone:
            raise ValueError("Customer phone number is required.")

        clean_name = (name or "").strip() or f"Customer {norm_phone}"
        clean_city = (city or "").strip()
        clean_address = (address or "").strip()

        # Search existing partner by normalized phone or raw phone
        Partner = self.sudo()
        partner = Partner.search(
            ["|", ("phone", "=", norm_phone), ("phone", "=", phone.strip())],
            limit=1,
        )
        if not partner:
            # Fallback: check partners whose phone digits match norm_phone
            candidates = Partner.search([("phone", "ilike", norm_phone[-9:])], limit=10)
            for cand in candidates:
                if normalize_pk_phone(cand.phone) == norm_phone:
                    partner = cand
                    break

        if partner:
            update_vals = {"is_dawaio_customer": True}
            if clean_name and partner.name != clean_name:
                update_vals["name"] = clean_name
            if partner.phone != norm_phone:
                update_vals["phone"] = norm_phone
            if clean_address:
                update_vals["street"] = clean_address
            if clean_city:
                update_vals["city"] = clean_city
            if "customer_rank" in partner._fields and partner.customer_rank < 1:
                update_vals["customer_rank"] = 1
            partner.write(update_vals)
            return partner

        create_vals = {
            "name": clean_name,
            "phone": norm_phone,
            "street": clean_address or False,
            "city": clean_city or False,
            "is_dawaio_customer": True,
        }
        if "customer_rank" in Partner._fields:
            create_vals["customer_rank"] = 1

        return Partner.create(create_vals)
