import json
import logging
import re
import urllib.error
import urllib.request

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


def notify_nextjs_revalidate(env, tags):
    """
    Send a cache-revalidation webhook to the Next.js storefront (/api/revalidate)
    so product, inventory, image and category updates go live immediately.
    """
    if not tags:
        return False

    IrConfig = env["ir.config_parameter"].sudo()
    nextjs_url = (IrConfig.get_param("dawaio.nextjs_url") or "http://localhost:3000").rstrip("/")
    secret = IrConfig.get_param("dawaio.revalidate_secret") or ""

    if not nextjs_url or not secret:
        _logger.info("Dawaio push skipped: dawaio.nextjs_url or dawaio.revalidate_secret not set.")
        return False

    url = f"{nextjs_url}/api/revalidate"
    payload = json.dumps({"tags": list(set(tags))}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-revalidate-secret": secret,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4) as resp:
            _logger.info("Dawaio pushed tags %s to Next.js (HTTP %s)", tags, resp.status)
            return resp.status == 200
    except urllib.error.URLError as exc:
        # If running inside Docker and localhost failed, try host.docker.internal fallback
        if "localhost" in nextjs_url or "127.0.0.1" in nextjs_url:
            alt_url = (
                nextjs_url.replace("localhost", "host.docker.internal")
                .replace("127.0.0.1", "host.docker.internal")
                + "/api/revalidate"
            )
            try:
                alt_req = urllib.request.Request(
                    alt_url,
                    data=payload,
                    headers={
                        "Content-Type": "application/json",
                        "x-revalidate-secret": secret,
                    },
                    method="POST",
                )
                with urllib.request.urlopen(alt_req, timeout=4) as resp:
                    _logger.info("Dawaio pushed tags %s via host.docker.internal (HTTP %s)", tags, resp.status)
                    return resp.status == 200
            except Exception:
                pass
        _logger.warning("Could not reach Next.js revalidate endpoint (%s): %s", url, exc)
        return False
    except Exception as exc:
        _logger.warning("Error pushing to Next.js revalidate endpoint (%s): %s", url, exc)
        return False


class DawaioCategory(models.Model):
    """
    Storefront display categories — completely separate from Odoo's internal
    product categories (which drive accounting and FEFO rules).
    Staff can rename, reorder or restructure these freely without touching
    inventory or accounting.
    """
    _name = "dawaio.category"
    _description = "Dawaio Storefront Category"
    _order = "sequence, name"
    _parent_name = "parent_id"
    _parent_store = True

    # ── Basic info ──────────────────────────────────────────────────────────
    name = fields.Char(string="Category Name", required=True, translate=False)

    slug = fields.Char(
        string="URL Slug",
        required=True,
        copy=False,
        help="Short web-friendly identifier used in the URL, e.g. pain-fever. "
             "Auto-generated from the name; you can edit it.",
    )

    image = fields.Image(
        string="Category Image",
        max_width=800,
        max_height=800,
    )

    sequence = fields.Integer(
        string="Position",
        default=10,
        help="Lower number appears first on the website.",
    )

    is_published = fields.Boolean(
        string="Show on Website",
        default=False,
        help="Only published categories are sent to the storefront.",
    )

    # ── Hierarchy ────────────────────────────────────────────────────────────
    parent_id = fields.Many2one(
        "dawaio.category",
        string="Parent Category",
        ondelete="restrict",
        index=True,
    )
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many(
        "dawaio.category",
        "parent_id",
        string="Sub-categories",
    )
    parent_slug = fields.Char(
        string="Parent Slug",
        related="parent_id.slug",
        store=False,
        readonly=True,
    )

    # ── Products ─────────────────────────────────────────────────────────────
    product_ids = fields.Many2many(
        "product.template",
        "dawaio_category_product_rel",
        "category_id",
        "product_id",
        string="Products",
    )

    product_count = fields.Integer(
        string="Published Products",
        compute="_compute_product_count",
        store=False,
    )

    # ── Constraints & auto-slug ──────────────────────────────────────────────
    _sql_constraints = [
        ("slug_unique", "UNIQUE(slug)", "A category with this slug already exists."),
    ]

    @api.depends("product_ids", "product_ids.storefront_published")
    def _compute_product_count(self):
        for rec in self:
            rec.product_count = len(
                rec.product_ids.filtered("storefront_published")
            )

    @api.model
    def _slugify(self, name):
        """Convert a display name to a URL-safe slug."""
        slug = (name or "").lower().strip()
        slug = re.sub(r"[^\w\s-]", "", slug)
        slug = re.sub(r"[\s_]+", "-", slug)
        slug = re.sub(r"-+", "-", slug).strip("-")
        return slug or "category"

    @api.onchange("name")
    def _onchange_name_slug(self):
        """Auto-fill slug when name is typed, unless the user has already set one."""
        if self.name and not self.slug:
            self.slug = self._slugify(self.name)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name") and not vals.get("slug"):
                vals["slug"] = self._slugify(vals["name"])
        records = super().create(vals_list)
        if any(records.mapped("is_published")):
            notify_nextjs_revalidate(self.env, ["categories", "home", "config"])
        return records

    def write(self, vals):
        res = super().write(vals)
        notify_nextjs_revalidate(self.env, ["categories", "home", "config"])
        return res

    def action_push_categories_to_website(self):
        """Server action / button to publish and push categories to the website."""
        for rec in self:
            if not rec.slug and rec.name:
                rec.slug = self._slugify(rec.name)
        self.write({"is_published": True})
        ok = notify_nextjs_revalidate(self.env, ["categories", "home", "config", "products"])
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Categories Pushed to Website",
                "message": (
                    f"{len(self)} category(ies) published and synced to the website."
                    if ok
                    else f"{len(self)} category(ies) marked as published in Odoo (website cache will refresh on next fetch)."
                ),
                "type": "success",
                "sticky": False,
            },
        }
