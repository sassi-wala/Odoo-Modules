from odoo import _, api, fields, models


class EventdWizard(models.TransientModel):
    """Assistant : l'utilisateur choisit le type d'événement, la salle et ses règles."""
    _name = 'eventd.wizard'
    _description = "Assistant de création d'événement"

    name = fields.Char(string="Nom de l'événement", required=True)
    date = fields.Date(string='Date', default=fields.Date.context_today)
    type_id = fields.Many2one('eventd.event.type', string="Type d'événement", required=True)
    room_id = fields.Many2one(
        'eventd.room', string='Salle existante',
        help='Laissez vide pour créer une nouvelle salle aux dimensions ci-dessous.')
    room_width = fields.Float(string='Largeur (m)', default=20.0)
    room_length = fields.Float(string='Longueur (m)', default=12.0)
    room_shape = fields.Selection(
        [('rect', 'Rectangle'), ('L', 'En L'), ('U', 'En U'), ('T', 'En T')],
        string='Forme de la salle', default='rect', required=True)
    expected_guests = fields.Integer(
        string='Invités prévus',
        help="Sert à choisir le nombre de tables ou de rangées de la disposition de départ.")

    @api.onchange('type_id')
    def _onchange_type_id(self):
        if self.type_id and not self.room_id:
            self.room_width = self.type_id.default_width or 20.0
            self.room_length = self.type_id.default_length or 12.0

    def action_create(self):
        self.ensure_one()
        room = self.room_id
        if not room:
            room = self.env['eventd.room'].create({
                'name': _('Salle de %s', self.name),
                'width': self.room_width, 'length': self.room_length,
            })
            if self.room_shape != 'rect':
                room.apply_shape(self.room_shape)
        event = self.env['eventd.event'].create({
            'name': self.name, 'date': self.date, 'type_id': self.type_id.id,
            'room_id': room.id, 'expected_guests': self.expected_guests,
            'rule_group_mode': self.type_id.default_group_mode or 'together',
            'fill_limit': self.type_id.default_fill_limit or 100,
        })
        if self.type_id.layout and self.type_id.layout != 'none':
            event.apply_layout()
        return event.action_open_plan()
