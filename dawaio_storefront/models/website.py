from collections import defaultdict
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.http import request

DEFAULT_CONTACT_PHONE = "0341 2671505"
DEFAULT_CONTACT_EMAIL = "nadimushtaq12@gmail.com"


class Website(models.Model):
    _inherit = "website"

    dw_hero_banner_interval = fields.Integer(
        string="Hero Banner Interval (seconds)",
        default=4,
        help="Auto-rotation interval in seconds for the homepage hero banner slideshow (3 to 5 seconds).",
    )

    @api.constrains("dw_hero_banner_interval")
    def _check_dw_hero_banner_interval(self):
        for website in self:
            if not (3 <= (website.dw_hero_banner_interval or 0) <= 5):
                raise ValidationError(
                    _("Hero banner rotation interval must be between 3 and 5 seconds.")
                )

    def _dw_contact_info(self):
        """Return display and href values for storefront contact details (company record with fallback)."""
        self.ensure_one()
        company = self.sudo().company_id
        phone_display = (company.phone or "").strip() or DEFAULT_CONTACT_PHONE
        email = (company.email or "").strip() or DEFAULT_CONTACT_EMAIL

        # Normalize local 03xx Pakistani numbers to +923xx for tel: links; preserve existing + numbers.
        cleaned = re.sub(r"[^\d+]", "", phone_display)
        if cleaned.startswith("0") and len(cleaned) == 11:
            tel_number = "+92" + cleaned[1:]
        else:
            tel_number = cleaned

        return {
            "phone_display": phone_display,
            "phone_href": f"tel:{tel_number}" if tel_number else "",
            "email": email,
            "email_href": f"mailto:{email}" if email else "",
        }

    def _dw_category_tree(self):
        """Return all eCommerce categories from Odoo in hierarchical order with live product counts."""
        self.ensure_one()
        Category = self.env["product.public.category"]
        categories = Category.search(self.website_domain(), order="sequence, name, id")
        if not categories:
            return {"items": [], "tree": [], "roots": Category, "total_products": 0}

        # Map each category to its ancestor chain so product counts include subcategories.
        cat_ids = set(categories.ids)
        parent_map = {
            c.id: (c.parent_id.id if c.parent_id and c.parent_id.id in cat_ids else False)
            for c in categories
        }
        children_map = defaultdict(list)
        for c in categories:
            children_map[parent_map[c.id]].append(c)

        published = self.env["product.template"].search(self.sale_product_domain())
        total_products = len(published)
        cat_products = defaultdict(set)
        for prod in published:
            for cid in prod.public_categ_ids.ids:
                cur = cid
                visited = set()
                while cur and cur in cat_ids and cur not in visited:
                    visited.add(cur)
                    cat_products[cur].add(prod.id)
                    cur = parent_map.get(cur)

        items = []

        def _build_tree(parent_id, depth, trail=frozenset()):
            nodes = []
            for cat in children_map.get(parent_id, ()):
                if cat.id in trail:
                    continue
                count = len(cat_products.get(cat.id, ()))
                items.append({
                    "rec": cat,
                    "id": cat.id,
                    "name": cat.name,
                    "depth": depth,
                    "count": count,
                })
                nodes.append({
                    "id": cat.id,
                    "name": cat.name,
                    "children": _build_tree(cat.id, depth + 1, trail | {cat.id}),
                })
            return nodes

        tree = _build_tree(False, 0)
        roots = Category.browse([c.id for c in children_map.get(False, ())])
        return {
            "items": items,
            "tree": tree,
            "roots": roots,
            "total_products": total_products,
        }

    def _dw_active_category_ids(self, active_cat):
        """Return the set of IDs containing active_cat and all its ancestors."""
        ids = set()
        cur = active_cat
        while cur and cur.id not in ids:
            ids.add(cur.id)
            cur = cur.parent_id
        return ids

    def _dw_active_category(self, category=None):
        """Resolve the currently selected product.public.category from context or query string."""
        self.ensure_one()
        Category = self.env["product.public.category"]
        if category and getattr(category, "_name", None) == "product.public.category":
            return category.exists()
        raw = category if category is not None else (request.params.get("category") if request else None)
        if raw is None:
            return Category
        try:
            cat_id = int(raw)
        except (TypeError, ValueError):
            return Category
        return Category.search(self.website_domain() + [("id", "=", cat_id)], limit=1)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    dw_hero_banner_interval = fields.Integer(
        related="website_id.dw_hero_banner_interval",
        readonly=False,
    )
