from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    dw_brand = fields.Char(string="Brand / Manufacturer")
    dw_generic_name = fields.Char(string="Generic name")
    dw_strength = fields.Char(string="Strength / Form", help="e.g. 500 mg tablets")
    dw_pack_size = fields.Char(string="Pack size", help="e.g. Strip of 10")
    dw_requires_rx = fields.Boolean(string="Prescription required")
