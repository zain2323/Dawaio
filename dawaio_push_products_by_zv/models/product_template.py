import re
from datetime import date, timedelta

from odoo import api, fields, models
from .dawaio_category import notify_nextjs_revalidate

STOREFRONT_SYNC_FIELDS = {
    "name",
    "list_price",
    "image_1920",
    "storefront_published",
    "is_rx",
    "compare_price",
    "generic_name",
    "dosage_form",
    "strength",
    "pack_size",
    "dawaio_brand_id",
    "manufacturer",
    "drap_reg_no",
    "web_description",
    "usage_info",
    "warnings",
    "slug",
    "seo_title",
    "seo_description",
    "dawaio_category_ids",
    "min_shelf_life_days",
    "max_qty_per_order",
}


class ProductTemplate(models.Model):
    """
    Extends the standard product with every field the Dawaio storefront needs.
    When 'storefront_published' (Push to Website) is ticked — or when the
    'Push to Dawaio Website' Server Action is run — the product along with its
    live inventory, image, pricing and pharmacy details is published and
    pushed to the Next.js website.
    """
    _inherit = "product.template"

    # ── Publishing / Push toggle ──────────────────────────────────────────────
    storefront_published = fields.Boolean(
        string="Push to Website (Show on Website)",
        default=False,
        index=True,
        help="Tick this box to push this product (along with its live inventory, "
             "image, price and pharmacy details) to the Dawaio website. "
             "Untick to remove it from the website immediately.",
    )

    last_pushed_at = fields.Datetime(
        string="Last Pushed to Website",
        readonly=True,
        copy=False,
        help="Timestamp of the last push/sync of this product to the Dawaio website.",
    )

    # ── Pharmacy / regulatory ─────────────────────────────────────────────────
    is_rx = fields.Boolean(
        string="Prescription Required",
        default=False,
        help="When ticked, the website shows an Rx badge and requires a "
             "prescription upload at checkout.",
    )

    # ── Pricing ───────────────────────────────────────────────────────────────
    compare_price = fields.Float(
        string="Old Price (Strike-through)",
        digits="Product Price",
        default=0.0,
        help="Set this higher than the sale price to display an 'X% off' label "
             "and list the product on the Offers page. Leave 0 if there is no offer.",
    )

    # ── Pharmacy product details ──────────────────────────────────────────────
    generic_name = fields.Char(
        string="Generic / Molecule Name",
        help="Active ingredient name, e.g. Paracetamol. Used for search and "
             "for suggesting alternative products.",
    )

    dosage_form = fields.Selection(
        selection=[
            ("tablet",  "Tablet"),
            ("capsule", "Capsule"),
            ("syrup",   "Syrup"),
            ("cream",   "Cream"),
            ("drops",   "Drops"),
            ("sachet",  "Sachet"),
            ("device",  "Device"),
            ("other",   "Other"),
        ],
        string="Dosage Form",
        default="tablet",
    )

    strength = fields.Char(
        string="Strength",
        help="e.g. 500 mg, 10 mg / 5 ml",
    )

    pack_size = fields.Char(
        string="Pack Size",
        help="e.g. 20 tablets, 60 ml bottle",
    )

    dawaio_brand_id = fields.Many2one(
        "dawaio.brand",
        string="Brand",
        index=True,
        help="Product brand for 'Shop by Brand' on the Dawaio website (e.g. GSK, Abbott, Getz Pharma).",
    )

    manufacturer = fields.Char(string="Manufacturer")

    drap_reg_no = fields.Char(
        string="DRAP Registration No.",
        help="Drug Regulatory Authority of Pakistan registration number.",
    )

    # ── Web content ───────────────────────────────────────────────────────────
    web_description = fields.Text(
        string="Product Description",
        help="Displayed on the product page. Keep it plain and clear.",
    )

    usage_info = fields.Text(
        string="How to Use",
        help="Dosage and administration instructions shown on the product page.",
    )

    warnings = fields.Text(
        string="Warnings / Precautions",
        help="Safety warnings displayed on the product page.",
    )

    # ── SEO ───────────────────────────────────────────────────────────────────
    slug = fields.Char(
        string="URL Slug",
        copy=False,
        index=True,
        help="Short web-friendly identifier used in the URL, e.g. febrix-500. "
             "Auto-generated from the product name; you can edit it.",
    )

    seo_title = fields.Char(
        string="SEO Title",
        help="Overrides the browser tab title and search-engine headline. "
             "Leave blank to use the product name.",
    )

    seo_description = fields.Text(
        string="SEO Description",
        help="Short summary shown in search-engine results (≤160 characters).",
    )

    # ── Storefront category ───────────────────────────────────────────────────
    dawaio_category_ids = fields.Many2many(
        "dawaio.category",
        "dawaio_category_product_rel",
        "product_id",
        "category_id",
        string="Storefront Categories",
        help="Which display categories this product appears under on the website. "
             "This is independent of the internal product category.",
    )

    # ── Stock / availability ──────────────────────────────────────────────────
    min_shelf_life_days = fields.Integer(
        string="Minimum Shelf Life (days)",
        default=30,
        help="Lots expiring within this many days are excluded from the "
             "storefront stock count — they will not be sold online.",
    )

    max_qty_per_order = fields.Integer(
        string="Max Qty Per Order",
        default=10,
        help="Maximum units a customer may purchase in a single online order.",
    )

    storefront_available_qty = fields.Float(
        string="Website Available Qty",
        compute="_compute_storefront_in_stock",
        store=False,
        help="Live unreserved, unexpired stock quantity available for the website.",
    )

    storefront_in_stock = fields.Boolean(
        string="In Stock (Storefront)",
        compute="_compute_storefront_in_stock",
        store=False,
        help="True when there is at least one unit of valid (unexpired, not "
             "near-expiry) unreserved stock available for online orders.",
    )

    # ── Slug helpers ──────────────────────────────────────────────────────────
    @staticmethod
    def _slugify(name: str) -> str:
        slug = (name or "").lower().strip()
        slug = re.sub(r"[^\w\s-]", "", slug)
        slug = re.sub(r"[\s_]+", "-", slug)
        slug = re.sub(r"-+", "-", slug).strip("-")
        return slug or "product"

    def _ensure_unique_slug(self, base_slug: str, exclude_id: int = 0) -> str:
        slug = base_slug or "product"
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

    def _build_revalidate_tags(self):
        tags = ["products", "categories", "home"]
        for rec in self:
            if rec.slug and re.match(r"^[a-z0-9-]+$", rec.slug):
                tags.append(f"product:{rec.slug}")
        return list(set(tags))

    @api.onchange("dawaio_brand_id")
    def _onchange_dawaio_brand_id(self):
        if self.dawaio_brand_id and not self.manufacturer:
            self.manufacturer = self.dawaio_brand_id.name

    @api.model_create_multi
    def create(self, vals_list):
        now = fields.Datetime.now()
        Brand = self.env["dawaio.brand"].sudo()
        for vals in vals_list:
            if vals.get("name") and not vals.get("slug"):
                vals["slug"] = self._ensure_unique_slug(self._slugify(vals["name"]))
            if not vals.get("dawaio_brand_id") and vals.get("manufacturer"):
                brand = Brand.find_or_create_by_name(vals["manufacturer"])
                if brand:
                    vals["dawaio_brand_id"] = brand.id
            elif vals.get("dawaio_brand_id") and not vals.get("manufacturer"):
                brand = Brand.browse(vals["dawaio_brand_id"]).exists()
                if brand:
                    vals["manufacturer"] = brand.name
            if vals.get("storefront_published"):
                vals["last_pushed_at"] = now
        records = super().create(vals_list)
        published = records.filtered("storefront_published")
        if published:
            notify_nextjs_revalidate(self.env, published._build_revalidate_tags())
        return records

    def write(self, vals):
        # Avoid infinite recursion when updating last_pushed_at
        if self.env.context.get("skip_dawaio_push"):
            return super().write(vals)

        was_published = {rec.id: rec.storefront_published for rec in self}
        old_slugs = [
            f"product:{rec.slug}"
            for rec in self
            if rec.slug and re.match(r"^[a-z0-9-]+$", rec.slug)
        ]

        res = super().write(vals)

        # Ensure every product that is now published has a valid slug and brand sync
        Brand = self.env["dawaio.brand"].sudo()
        for rec in self:
            fix_vals = {}
            if rec.storefront_published and not rec.slug and rec.name:
                fix_vals["slug"] = self._ensure_unique_slug(self._slugify(rec.name), exclude_id=rec.id)
            if not rec.dawaio_brand_id and rec.manufacturer:
                brand = Brand.find_or_create_by_name(rec.manufacturer)
                if brand:
                    fix_vals["dawaio_brand_id"] = brand.id
            elif rec.dawaio_brand_id and not rec.manufacturer:
                fix_vals["manufacturer"] = rec.dawaio_brand_id.name
            if fix_vals:
                rec.with_context(skip_dawaio_push=True).write(fix_vals)

        # Determine if we need to push to website
        touched_sync_fields = bool(STOREFRONT_SYNC_FIELDS.intersection(vals.keys()))
        affected = self.filtered(
            lambda r: r.storefront_published or was_published.get(r.id)
        )

        if touched_sync_fields and affected:
            now = fields.Datetime.now()
            published_now = affected.filtered("storefront_published")
            if published_now:
                published_now.with_context(skip_dawaio_push=True).write({"last_pushed_at": now})
            tags = list(set(affected._build_revalidate_tags() + old_slugs))
            notify_nextjs_revalidate(self.env, tags)

        return res

    # ── Server Action & Form Button: Push to Website ──────────────────────────
    def action_push_to_website(self):
        """
        Pushes the selected product(s) — along with their live inventory,
        product image, pricing, and pharmacy details — to the Dawaio website.
        Can be triggered from:
          1. The 'Push to Website' button on the product form
          2. The 'Push to Dawaio Website' Server Action in the Action menu
        """
        now = fields.Datetime.now()
        Brand = self.env["dawaio.brand"].sudo()
        for rec in self:
            vals = {
                "storefront_published": True,
                "last_pushed_at": now,
            }
            if not rec.slug and rec.name:
                vals["slug"] = self._ensure_unique_slug(self._slugify(rec.name), exclude_id=rec.id)
            if not rec.dawaio_brand_id and rec.manufacturer:
                brand = Brand.find_or_create_by_name(rec.manufacturer)
                if brand:
                    vals["dawaio_brand_id"] = brand.id
            elif rec.dawaio_brand_id and not rec.manufacturer:
                vals["manufacturer"] = rec.dawaio_brand_id.name
            rec.with_context(skip_dawaio_push=True).write(vals)

        # Recompute live inventory
        self._compute_storefront_in_stock()
        in_stock_count = len(self.filtered("storefront_in_stock"))
        with_image_count = len(self.filtered("image_1920"))

        tags = self._build_revalidate_tags()
        ok = notify_nextjs_revalidate(self.env, tags)

        msg = (
            f"Pushed {len(self)} product(s) to Dawaio website "
            f"(In stock: {in_stock_count}, With image: {with_image_count})."
        )
        if not ok:
            msg += " Note: Website cache will refresh automatically when Next.js is reachable."

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Pushed to Dawaio Website",
                "message": msg,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.act_window_close"} if self.env.context.get("from_wizard") else None,
            },
        }

    def action_unpublish_from_website(self):
        """
        Unpublishes the selected product(s) from the Dawaio website and
        refreshes the website cache immediately.
        """
        tags = self._build_revalidate_tags()
        self.with_context(skip_dawaio_push=True).write({"storefront_published": False})
        notify_nextjs_revalidate(self.env, tags)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Removed from Dawaio Website",
                "message": f"{len(self)} product(s) unpublished from the website.",
                "type": "warning",
                "sticky": False,
            },
        }

    # ── Storefront stock computation ──────────────────────────────────────────
    def _get_live_available_qty(self):
        """
        Calculate live unreserved, unexpired stock quantity for a single
        product.template record.
        """
        self.ensure_one()
        variants = self.product_variant_ids
        if not variants:
            return 0.0

        today = date.today()
        cutoff = today + timedelta(days=max(0, self.min_shelf_life_days or 0))
        StockQuant = self.env["stock.quant"].sudo()

        # Check if any variant uses lot/serial tracking with expiration_date field
        has_lot_expiry_field = "use_expiration_date" in variants._fields
        tracked = variants.filtered(
            lambda v: v.tracking in ("lot", "serial")
            and (getattr(v, "use_expiration_date", False) if has_lot_expiry_field else True)
        )

        if tracked:
            quants = StockQuant.search([
                ("product_id", "in", tracked.ids),
                ("location_id.usage", "=", "internal"),
                ("lot_id", "!=", False),
            ])
            available = 0.0
            for quant in quants:
                lot = quant.lot_id
                exp_date = getattr(lot, "expiration_date", False)
                if exp_date:
                    exp_day = exp_date.date() if hasattr(exp_date, "date") else exp_date
                    if exp_day <= cutoff:
                        continue
                unreserved = quant.quantity - quant.reserved_quantity
                if unreserved > 0:
                    available += unreserved
            return max(0.0, available)
        else:
            # Standard unreserved stock in internal locations
            quants = StockQuant.search([
                ("product_id", "in", variants.ids),
                ("location_id.usage", "=", "internal"),
            ])
            if quants:
                available = sum(
                    max(0.0, q.quantity - q.reserved_quantity) for q in quants
                )
                return max(0.0, available)
            # Fallback to virtual_available
            forecasted = sum(variants.mapped("virtual_available"))
            return max(0.0, forecasted)

    @api.depends(
        "product_variant_ids",
        "product_variant_ids.qty_available",
        "product_variant_ids.virtual_available",
        "min_shelf_life_days",
        "storefront_published",
    )
    def _compute_storefront_in_stock(self):
        """
        Computes both `storefront_available_qty` and `storefront_in_stock`
        using unreserved, unexpired stock.
        """
        for tmpl in self:
            qty = tmpl._get_live_available_qty()
            tmpl.storefront_available_qty = qty
            tmpl.storefront_in_stock = bool(tmpl.storefront_published and qty > 0)


class ProductProduct(models.Model):
    """Allow running the Server Action from product.product (variants) list view as well."""
    _inherit = "product.product"

    def action_push_to_website(self):
        return self.mapped("product_tmpl_id").action_push_to_website()

    def action_unpublish_from_website(self):
        return self.mapped("product_tmpl_id").action_unpublish_from_website()


class StockQuant(models.Model):
    """
    Whenever stock changes (receipt, delivery, inventory adjustment, reservation)
    on a product that is published to the Dawaio website, automatically notify
    the website so inventory updates live.
    """
    _inherit = "stock.quant"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._notify_dawaio_stock_change()
        return records

    def write(self, vals):
        res = super().write(vals)
        if {"quantity", "reserved_quantity", "lot_id", "location_id"}.intersection(vals.keys()):
            self._notify_dawaio_stock_change()
        return res

    def _notify_dawaio_stock_change(self):
        templates = self.sudo().mapped("product_id.product_tmpl_id").filtered("storefront_published")
        if templates:
            notify_nextjs_revalidate(self.env, templates._build_revalidate_tags())
