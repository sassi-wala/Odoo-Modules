from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    waste_dormant_days = fields.Integer(
        string='Seuil de stock dormant par défaut (jours)',
        config_parameter='waste_radar.dormant_days',
        default=90,
    )
    waste_second_validation_threshold = fields.Float(
        string='Seuil de seconde validation',
        config_parameter='waste_radar.second_validation_threshold',
        default=0.0,
        help="Au-delà de cette valeur totale, une seconde validation par un autre "
             "responsable est requise. 0 = désactivé.",
    )
    waste_loss_location_id = fields.Many2one(
        'stock.location',
        string='Emplacement des pertes',
        domain="[('usage', 'in', ('inventory', 'customer'))]",
        config_parameter='waste_radar.loss_location_id',
        help="Emplacement virtuel de destination des mouvements de pertes. "
             "Par défaut : un emplacement de rebut de la société.",
    )
