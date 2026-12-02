from odoo import fields, models


class EventdGroup(models.Model):
    _name = 'eventd.group'
    _description = "Groupe d'invités"
    _order = 'name'

    name = fields.Char(string='Groupe', required=True)
    color = fields.Integer(
        string='Couleur', default=0,
        help="Numéro de 0 à 11 : détermine la couleur des chaises sur le plan.")
