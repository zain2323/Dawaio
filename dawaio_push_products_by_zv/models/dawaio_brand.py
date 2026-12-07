import re
from odoo import api, fields, models
from .dawaio_category import notify_nextjs_revalidate


class DawaioBrand(models.Model):
    """
    Storefront Brand model for 'Shop by Brand' on the Dawaio website.
    """
    _name = "dawaio.brand"
    _description = "Dawaio Storefront Brand"
    _order = "sequence, name"

    name = fields.Char(string="Brand Name", required=True, translate=False)
    slug = fields.Char(
        string="URL Slug",
        required=True,
        copy=False,
        index=True,
        help="Short web-friendly identifier used in the URL, e.g. gsk or abbott.",
    )
    image = fields.Image(
        string="Brand Logo",
        max_width=800,
        max_height=800,
    )
    sequence = fields.Integer(string="Position", default=10)
    is_published = fields.Boolean(
        string="Show on Website",
        default=True,
        help="Published brands appear in 'Shop by Brand' on the website.",
    )

    product_ids = fields.One2many(
        "product.template",
        "dawaio_brand_id",
        string="Products",
    )
    product_count = fields.Integer(
        string="Published Products",
        compute="_compute_product_count",
        store=False,
    )

    _sql_constraints = [
        ("slug_unique", "UNIQUE(slug)", "A brand with this slug already exists."),
    ]

    @api.depends("product_ids", "product_ids.storefront_published")
    def _compute_product_count(self):
        for rec in self:
            rec.product_count = len(rec.product_ids.filtered("storefront_published"))

    @api.model
    def _slugify(self, name):
        slug = (name or "").lower().strip()
        slug = re.sub(r"[^\w\s-]", "", slug)
        slug = re.sub(r"[\s_]+", "-", slug)
        slug = re.sub(r"-+", "-", slug).strip("-")
        return slug or "brand"

    def _ensure_unique_slug(self, base_slug: str, exclude_id: int = 0) -> str:
        slug = base_slug or "brand"
        candidate = slug
        counter = 2
        while True:
            domain = [("slug", "=", candidate)]
            if exclude_id:
                domain.append(("id", "!=", exclude_id))
            if not self.sudo().search_count(domain):
                return candidate
            candidate = f"{slug}-{counter}"
            counter += 1

    @api.onchange("name")
    def _onchange_name_slug(self):
        if self.name and not self.slug:
            self.slug = self._slugify(self.name)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name") and not vals.get("slug"):
                vals["slug"] = self._ensure_unique_slug(self._slugify(vals["name"]))
        records = super().create(vals_list)
        notify_nextjs_revalidate(self.env, ["config", "home", "products"])
        return records

    def write(self, vals):
        res = super().write(vals)
        notify_nextjs_revalidate(self.env, ["config", "home", "products"])
        return res

    @api.model
    def find_or_create_by_name(self, name: str):
        clean = (name or "").strip()
        if not clean:
            return self.browse()
        brand = self.sudo().search([("name", "=ilike", clean)], limit=1)
        if not brand:
            brand = self.sudo().create({
                "name": clean,
                "slug": self._ensure_unique_slug(self._slugify(clean)),
                "is_published": True,
            })
        return brand
