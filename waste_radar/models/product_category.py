from odoo import fields, models


class ProductCategory(models.Model):
    _inherit = 'product.category'

    waste_dormant_days = fields.Integer(
        string='Seuil de stock dormant (jours)',
        help="Nombre de jours sans mouvement sortant avant qu'un produit de cette catégorie "
             "soit considéré comme dormant. 0 = utiliser le seuil global.",
    )
