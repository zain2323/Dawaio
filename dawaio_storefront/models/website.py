from collections import defaultdict

from odoo import models
from odoo.http import request


class Website(models.Model):
    _inherit = "website"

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
