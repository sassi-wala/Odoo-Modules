from odoo import fields, models


class WasteReason(models.Model):
    _name = 'waste.reason'
    _description = 'Motif de perte'
    _order = 'name'

    name = fields.Char(string='Motif', required=True, translate=True)
    code = fields.Char(string='Code')
    requires_photo = fields.Boolean(string='Photo obligatoire')
    active = fields.Boolean(default=True)
