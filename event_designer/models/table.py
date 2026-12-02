import math

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

# Marge autour d'une table (en mètres) réservée aux chaises.
CHAIR_MARGIN = 0.8
ROW_SPACING = 0.55  # espace par chaise dans une rangée

SEATING_SHAPES = ('round', 'rect', 'row', 'zone')
DECOR_SHAPES = ('stage', 'dance', 'buffet', 'bar', 'door', 'screen', 'custom')
MAX_SEATS = {'round': 20, 'rect': 20, 'row': 40, 'zone': 2000}
# Dimensions par défaut (largeur, longueur en mètres) des éléments de décor.
DECOR_SIZES = {
    'stage': (6.0, 2.5), 'dance': (4.0, 4.0), 'buffet': (3.0, 1.0), 'bar': (3.0, 1.0),
    'door': (1.4, 0.4), 'screen': (3.0, 0.3), 'custom': (2.0, 2.0),
}
DEFAULT_NAMES = {
    'round': 'Table', 'rect': 'Table', 'row': 'Rangée', 'zone': 'Zone debout',
    'stage': 'Scène', 'dance': 'Piste de danse', 'buffet': 'Buffet', 'bar': 'Bar',
    'door': 'Entrée', 'screen': 'Écran', 'custom': 'Élément',
}


class EventdTable(models.Model):
    _name = 'eventd.table'
    _description = 'Élément du plan (table, rangée, scène...)'
    _order = 'event_id, name, id'

    name = fields.Char(string='Nom', required=True, default='Table')
    event_id = fields.Many2one(
        'eventd.event', string='Événement', required=True, ondelete='cascade', index=True)
    shape = fields.Selection(
        [('round', 'Table ronde'), ('rect', 'Table rectangulaire'),
         ('row', 'Rangée de chaises'), ('zone', 'Zone debout'),
         ('stage', 'Scène'), ('dance', 'Piste de danse'), ('buffet', 'Buffet'),
         ('bar', 'Bar'), ('door', 'Porte / entrée'), ('screen', 'Écran'),
         ('custom', 'Autre élément')],
        string='Type', required=True, default='round')
    is_seating = fields.Boolean(
        string='Accueille des invités', compute='_compute_is_seating', store=True)
    seats = fields.Integer(string='Places', default=8)
    size_w = fields.Float(
        string='Largeur (m)', help="0 = taille automatique (zones et éléments de décor).")
    size_l = fields.Float(
        string='Longueur (m)', help="0 = taille automatique (zones et éléments de décor).")
    rotated = fields.Boolean(string='Pivoté à 90°')
    pos_x = fields.Float(string='Position X (m)', default=3.0)
    pos_y = fields.Float(string='Position Y (m)', default=3.0)
    guest_ids = fields.One2many('eventd.guest', 'table_id', string='Invités')
    seated_count = fields.Integer(
        string='Placés', compute='_compute_occupancy', store=True)
    free_seats = fields.Integer(
        string='Places libres', compute='_compute_occupancy', store=True)
    state = fields.Selection(
        [('free', 'Places libres'), ('full', 'Complète'), ('over', 'Surcapacité'),
         ('none', 'Décor')],
        string='Statut', compute='_compute_occupancy', store=True)

    @api.depends('shape')
    def _compute_is_seating(self):
        for table in self:
            table.is_seating = table.shape in SEATING_SHAPES

    @api.depends('guest_ids', 'seats', 'shape')
    def _compute_occupancy(self):
        for table in self:
            if table.shape not in SEATING_SHAPES:
                table.seated_count = 0
                table.free_seats = 0
                table.state = 'none'
                continue
            seated = len(table.guest_ids)
            table.seated_count = seated
            table.free_seats = max(table.seats - seated, 0)
            if seated > table.seats:
                table.state = 'over'
            elif seated == table.seats:
                table.state = 'full'
            else:
                table.state = 'free'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('shape') in DECOR_SHAPES:
                vals['seats'] = 0
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('shape') in DECOR_SHAPES:
            vals = dict(vals, seats=0)
        elif 'seats' in vals and 'shape' not in vals and self \
                and all(t.shape in DECOR_SHAPES for t in self):
            vals = dict(vals, seats=0)
        return super().write(vals)

    @api.onchange('shape')
    def _onchange_shape(self):
        if self.shape in DECOR_SHAPES:
            self.seats = 0
        elif not self.seats:
            self.seats = {'row': 10, 'zone': 50}.get(self.shape, 8)

    @api.constrains('seats', 'shape', 'size_w', 'size_l')
    def _check_values(self):
        for table in self:
            if table.size_w < 0 or table.size_l < 0 or table.size_w > 100 or table.size_l > 100:
                raise ValidationError(_('Les dimensions doivent être comprises entre 0 et 100 m.'))
            if table.shape not in SEATING_SHAPES:
                continue
            maximum = MAX_SEATS[table.shape]
            if table.seats < 1 or table.seats > maximum:
                raise ValidationError(_(
                    '%(name)s doit avoir entre 1 et %(max)s places.', name=table.name, max=maximum))
            seated = self.env['eventd.guest'].search_count([('table_id', '=', table.id)])
            if seated > table.seats and table.event_id.strict_capacity:
                raise ValidationError(_(
                    '%(table)s a %(seated)s invités : impossible de descendre à %(seats)s places.',
                    table=table.name, seated=seated, seats=table.seats))

    def _get_geometry(self):
        """Dimensions en mètres.

        ``body_w/body_h`` : corps de l'élément ; ``w/h`` : emprise avec les chaises ;
        ``base_w/base_l`` : taille avant rotation (pour les réglages) ;
        ``rotated`` : les dimensions sont déjà échangées.
        """
        self.ensure_one()
        shape = self.shape
        if shape == 'round':
            diameter = round(0.8 + 0.1 * self.seats, 2)
            bw = bh = diameter
            w = h = round(diameter + CHAIR_MARGIN, 2)
        elif shape == 'rect':
            per_side = max(1, math.ceil(self.seats / 2))
            bw = round(max(1.2, 0.6 * per_side), 2)
            bh = 0.9
            w, h = round(bw + 0.4, 2), round(bh + CHAIR_MARGIN, 2)
        elif shape == 'row':
            bw = round(self.seats * ROW_SPACING, 2)
            bh = 0.35
            w, h = round(bw + 0.2, 2), 0.7
        elif shape == 'zone':
            bw = self.size_w or 8.0
            bh = self.size_l or 5.0
            w, h = bw, bh
        else:
            default_w, default_l = DECOR_SIZES.get(shape, (2.0, 2.0))
            bw = self.size_w or default_w
            bh = self.size_l or default_l
            w, h = bw, bh
        geo = {'base_w': round(bw, 2), 'base_l': round(bh, 2)}
        if self.rotated:
            bw, bh, w, h = bh, bw, h, w
        geo.update({
            'body_w': round(bw, 2), 'body_h': round(bh, 2),
            'w': round(w, 2), 'h': round(h, 2), 'rotated': bool(self.rotated),
        })
        return geo
