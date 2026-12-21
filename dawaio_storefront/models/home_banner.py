from odoo import fields, models


class DawaioHomeBanner(models.Model):
    _name = "dawaio.home.banner"
    _description = "Dawaio Homepage Hero Banner"
    _inherit = ["website.multi.mixin"]
    _order = "sequence asc, id asc"

    name = fields.Char(
        string="Title",
        required=True,
        help="Internal label and accessible alt text for this banner.",
    )
    image = fields.Image(
        string="Banner Image",
        required=True,
        max_width=1920,
        max_height=1080,
    )
    link_url = fields.Char(
        string="Link URL",
        help="Optional URL to open when a visitor clicks this banner (e.g. /shop or /shop?category=7).",
    )
    sequence = fields.Integer(string="Sequence", default=10)
    active = fields.Boolean(string="Active", default=True)
