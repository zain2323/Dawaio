from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    dw_brand = fields.Char(string="Brand / Manufacturer")
    dw_generic_name = fields.Char(string="Generic name")
    dw_strength = fields.Char(string="Strength / Form", help="e.g. 500 mg tablets")
    dw_pack_size = fields.Char(string="Pack size", help="e.g. Strip of 10")
    prescription_required = fields.Boolean(
        string="Prescription Required",
        default=False,
        help="Require customers to upload a valid doctor's prescription before adding this product to cart.",
    )

    def _get_combination_info(
        self,
        combination=False,
        product_id=False,
        add_qty=1.0,
        parent_combination=False,
        only_template=False,
    ):
        res = super()._get_combination_info(
            combination=combination,
            product_id=product_id,
            add_qty=add_qty,
            parent_combination=parent_combination,
            only_template=only_template,
        )
        res["prescription_required"] = bool(self.prescription_required)
        return res
