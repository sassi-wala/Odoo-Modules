from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EventdRoomBlock(models.Model):
    """Zone fermée d'une salle (mur, colonne, coin inutilisable...).

    En retirant des rectangles à la salle on obtient des formes en L, en U, en T...
    """
    _name = 'eventd.room.block'
    _description = 'Zone fermée de la salle'
    _order = 'room_id, id'

    name = fields.Char(string='Nom', required=True, default='Zone fermée')
    room_id = fields.Many2one(
        'eventd.room', string='Salle', required=True, ondelete='cascade', index=True)
    x = fields.Float(string='X (m)', help='Distance depuis le bord gauche.')
    y = fields.Float(string='Y (m)', help='Distance depuis le bord haut.')
    w = fields.Float(string='Largeur (m)', default=2.0)
    l = fields.Float(string='Longueur (m)', default=2.0)

    @api.constrains('w', 'l')
    def _check_size(self):
        for block in self:
            if block.w <= 0 or block.l <= 0:
                raise ValidationError(_('Une zone fermée doit avoir une largeur et une longueur positives.'))


class EventdRoom(models.Model):
    _name = 'eventd.room'
    _description = 'Salle'
    _order = 'name'

    name = fields.Char(string='Nom de la salle', required=True)
    width = fields.Float(string='Largeur (m)', required=True, default=20.0)
    length = fields.Float(string='Longueur (m)', required=True, default=12.0)
    block_ids = fields.One2many('eventd.room.block', 'room_id', string='Zones fermées')
    area = fields.Float(string='Surface utilisable (m²)', compute='_compute_area')
    event_ids = fields.One2many('eventd.event', 'room_id', string='Événements')

    @api.depends('width', 'length', 'block_ids.w', 'block_ids.l')
    def _compute_area(self):
        for room in self:
            blocked = sum(b.w * b.l for b in room.block_ids)
            room.area = max(room.width * room.length - blocked, 0.0)

    @api.constrains('width', 'length')
    def _check_dimensions(self):
        for room in self:
            if room.width < 4 or room.length < 4:
                raise ValidationError(_('Une salle doit mesurer au moins 4 m x 4 m.'))
            if room.width > 100 or room.length > 100:
                raise ValidationError(_('Une salle ne peut pas dépasser 100 m x 100 m.'))

    def apply_shape(self, kind='rect'):
        """Remplace les zones fermées par celles d'une forme prédéfinie : rect, L, U, T."""
        self.ensure_one()
        width, length = self.width, self.length
        r = lambda v: round(v * 2) / 2  # arrondi au demi-mètre
        blocks = []
        if kind == 'L':
            blocks = [(r(width * 0.6), 0.0, r(width * 0.4), r(length * 0.5))]
        elif kind == 'U':
            blocks = [(r(width * 0.35), 0.0, r(width * 0.3), r(length * 0.6))]
        elif kind == 'T':
            blocks = [(0.0, r(length * 0.5), r(width * 0.3), r(length * 0.5)),
                      (r(width * 0.7), r(length * 0.5), r(width * 0.3), r(length * 0.5))]
        self.block_ids.unlink()
        self.env['eventd.room.block'].create([{
            'name': _('Zone fermée'), 'room_id': self.id, 'x': x, 'y': y, 'w': w, 'l': l,
        } for x, y, w, l in blocks])
        return True
