from odoo import fields, models


class EventdEventType(models.Model):
    """Type d'événement : propose une disposition de départ et des règles par défaut."""
    _name = 'eventd.event.type'
    _description = "Type d'événement"
    _order = 'sequence, name'

    name = fields.Char(string='Type', required=True)
    sequence = fields.Integer(default=10)
    description = fields.Text(string='Description')
    layout = fields.Selection(
        [('banquet', 'Banquet : tables rondes, scène, piste de danse'),
         ('theatre', 'Conférence : rangées de chaises face à la scène'),
         ('meeting', 'Réunion : grandes tables et écran'),
         ('concert', 'Concert : scène et zone debout'),
         ('none', 'Libre : salle vide')],
        string='Disposition de départ', required=True, default='none')
    seats_per_unit = fields.Integer(
        string='Places par table ou par rangée', default=8,
        help="Nombre de places d'une table (banquet, réunion) ou d'une rangée (conférence).")
    default_width = fields.Float(string='Largeur conseillée (m)', default=20.0)
    default_length = fields.Float(string='Longueur conseillée (m)', default=12.0)
    default_group_mode = fields.Selection(
        [('together', 'Garder les groupes ensemble'),
         ('mix', 'Mélanger les groupes'),
         ('free', 'Remplir dans l\'ordre')],
        string='Répartition par défaut', default='together')
    default_fill_limit = fields.Integer(string='Remplissage maximal par défaut (%)', default=100)
