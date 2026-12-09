from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    dw_drug_licence = fields.Char(string="Drug licence no.")
    dw_pharmacist_name = fields.Char(string="Pharmacist name")
    dw_pharmacist_reg = fields.Char(string="Pharmacist registration no.")
