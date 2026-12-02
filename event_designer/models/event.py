import math
from collections import Counter

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .assignment import plan_assignment
from .table import DECOR_SHAPES, DEFAULT_NAMES, MAX_SEATS, SEATING_SHAPES

EPS = 0.001


def _overlap(cx1, cy1, w1, h1, cx2, cy2, w2, h2):
    """Deux rectangles (centre + dimensions) se chevauchent-ils ?"""
    return abs(cx1 - cx2) < (w1 + w2) / 2 - EPS and abs(cy1 - cy2) < (h1 + h2) / 2 - EPS


class EventdEvent(models.Model):
    _name = 'eventd.event'
    _description = 'Événement'
    _order = 'date desc, id desc'

    name = fields.Char(string="Nom de l'événement", required=True)
    date = fields.Date(string='Date', default=fields.Date.context_today)
    type_id = fields.Many2one('eventd.event.type', string="Type d'événement")
    room_id = fields.Many2one('eventd.room', string='Salle', required=True)
    expected_guests = fields.Integer(
        string='Invités prévus',
        help="Sert à dimensionner la disposition de départ quand la liste d'invités est vide.")
    state = fields.Selection(
        [('draft', 'En préparation'), ('ready', 'Prêt'), ('done', 'Terminé')],
        string='Statut', default='draft', required=True)
    table_ids = fields.One2many('eventd.table', 'event_id', string='Éléments du plan')
    guest_ids = fields.One2many('eventd.guest', 'event_id', string='Invités')

    # Règles choisies par l'organisateur
    rule_group_mode = fields.Selection(
        [('together', 'Garder les groupes ensemble'),
         ('mix', 'Mélanger les groupes'),
         ('free', "Remplir dans l'ordre")],
        string='Répartition automatique', default='together', required=True)
    rule_priority_group_id = fields.Many2one(
        'eventd.group', string='Groupe à placer devant',
        help="Ce groupe est placé en premier, sur les tables les plus proches de la scène "
             "(ou du haut de la salle s'il n'y a pas de scène).")
    fill_limit = fields.Integer(
        string='Remplissage maximal (%)', default=100,
        help="La répartition automatique ne remplit chaque table que jusqu'à ce pourcentage "
             "(par exemple 80 % pour laisser de la place aux invités de dernière minute).")
    strict_capacity = fields.Boolean(
        string='Interdire de dépasser la capacité', default=True,
        help="Décoché : on peut placer plus d'invités que de places, et une alerte s'affiche.")
    alert_capacity = fields.Boolean(string='Alerter si la capacité est dépassée', default=True)
    alert_unseated = fields.Boolean(string='Alerter pour les invités non placés', default=True)
    alert_overlap = fields.Boolean(string='Alerter si deux éléments se chevauchent', default=True)
    alert_bounds = fields.Boolean(
        string='Alerter si un élément sort de la salle ou touche une zone fermée', default=True)

    guests_count = fields.Integer(string='Invités', compute='_compute_stats')
    seated_count = fields.Integer(string='Placés', compute='_compute_stats')
    unseated_count = fields.Integer(string='Non placés', compute='_compute_stats')
    seats_count = fields.Integer(string='Places totales', compute='_compute_stats')
    free_seats = fields.Integer(string='Places libres', compute='_compute_stats')
    tables_count = fields.Integer(string='Tables et zones', compute='_compute_stats')
    occupancy = fields.Float(string="Taux d'occupation (%)", compute='_compute_stats')
    alerts_text = fields.Text(string='Alertes', compute='_compute_stats')
    alerts_count = fields.Integer(string="Nombre d'alertes", compute='_compute_stats')

    @api.constrains('fill_limit')
    def _check_fill_limit(self):
        for event in self:
            if event.fill_limit < 10 or event.fill_limit > 100:
                raise ValidationError(_('Le remplissage maximal doit être compris entre 10 et 100 %.'))

    @api.onchange('type_id')
    def _onchange_type_id(self):
        if self.type_id:
            self.rule_group_mode = self.type_id.default_group_mode or 'together'
            self.fill_limit = self.type_id.default_fill_limit or 100

    @api.depends(
        'guest_ids.table_id', 'table_ids.seats', 'table_ids.pos_x', 'table_ids.pos_y',
        'table_ids.shape', 'table_ids.rotated', 'table_ids.size_w', 'table_ids.size_l',
        'room_id.width', 'room_id.length', 'room_id.block_ids.x', 'room_id.block_ids.y',
        'room_id.block_ids.w', 'room_id.block_ids.l', 'alert_capacity', 'alert_unseated',
        'alert_overlap', 'alert_bounds', 'strict_capacity')
    def _compute_stats(self):
        for event in self:
            seating = event.table_ids.filtered('is_seating')
            guests = len(event.guest_ids)
            seated = len(event.guest_ids.filtered('table_id'))
            seats = sum(seating.mapped('seats'))
            event.guests_count = guests
            event.seated_count = seated
            event.unseated_count = guests - seated
            event.seats_count = seats
            event.free_seats = max(seats - seated, 0)
            event.tables_count = len(seating)
            event.occupancy = (seated / seats * 100.0) if seats else 0.0
            alerts = event._get_alerts()
            event.alerts_count = len(alerts)
            event.alerts_text = '\n'.join('• ' + a['text'] for a in alerts)

    # ------------------------------------------------------------------
    # Détection des problèmes
    # ------------------------------------------------------------------
    def _get_alerts(self):
        """Liste de ``{'level': 'danger'|'warning', 'text': str}`` selon les règles choisies."""
        self.ensure_one()
        alerts = []
        elements = self.table_ids
        seating = elements.filtered('is_seating')
        guests = len(self.guest_ids)
        seats = sum(seating.mapped('seats'))
        unseated = len(self.guest_ids.filtered(lambda g: not g.table_id))

        if self.alert_capacity:
            if not seating and guests:
                alerts.append({'level': 'danger', 'text': _(
                    "Aucune table ni zone d'accueil n'a été créée pour %s invités.", guests)})
            elif guests > seats:
                alerts.append({'level': 'danger', 'text': _(
                    'Capacité insuffisante : %(guests)s invités pour %(seats)s places '
                    '(il manque %(missing)s places).',
                    guests=guests, seats=seats, missing=guests - seats)})
            for table in seating:
                seated = len(table.guest_ids)
                if seated > table.seats:
                    alerts.append({'level': 'danger', 'text': _(
                        '%(table)s est en surcapacité : %(seated)s invités pour %(seats)s places.',
                        table=table.name, seated=seated, seats=table.seats)})
        if self.alert_unseated and unseated:
            alerts.append({'level': 'warning', 'text': _(
                '%s invité(s) ne sont pas encore placés.', unseated)})

        room = self.room_id
        if room and (self.alert_bounds or self.alert_overlap):
            geos = {t.id: t._get_geometry() for t in elements}
            if self.alert_bounds:
                blocks = room.block_ids
                for table in elements:
                    geo = geos[table.id]
                    if (table.pos_x - geo['w'] / 2 < -EPS or table.pos_y - geo['h'] / 2 < -EPS
                            or table.pos_x + geo['w'] / 2 > room.width + EPS
                            or table.pos_y + geo['h'] / 2 > room.length + EPS):
                        alerts.append({'level': 'warning', 'text': _(
                            '%s dépasse les limites de la salle.', table.name)})
                    for block in blocks:
                        if _overlap(table.pos_x, table.pos_y, geo['w'], geo['h'],
                                    block.x + block.w / 2, block.y + block.l / 2, block.w, block.l):
                            alerts.append({'level': 'warning', 'text': _(
                                '%(table)s est posé sur une zone fermée (%(block)s).',
                                table=table.name, block=block.name)})
            if self.alert_overlap:
                ordered = list(elements)
                for i, first in enumerate(ordered):
                    for second in ordered[i + 1:]:
                        g1, g2 = geos[first.id], geos[second.id]
                        if _overlap(first.pos_x, first.pos_y, g1['w'], g1['h'],
                                    second.pos_x, second.pos_y, g2['w'], g2['h']):
                            alerts.append({'level': 'warning', 'text': _(
                                '%(a)s et %(b)s se chevauchent.', a=first.name, b=second.name)})
        return alerts

    # ------------------------------------------------------------------
    # Boutons et actions
    # ------------------------------------------------------------------
    def action_open_plan(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'event_designer.plan',
            'name': _('Plan : %s', self.name),
            'params': {'event_id': self.id},
        }

    def action_view_guests(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Invités'),
            'res_model': 'eventd.guest',
            'view_mode': 'list,form',
            'domain': [('event_id', '=', self.id)],
            'context': {'default_event_id': self.id},
        }

    def action_view_unseated(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Invités non placés'),
            'res_model': 'eventd.guest',
            'view_mode': 'list,form',
            'domain': [('event_id', '=', self.id), ('table_id', '=', False)],
            'context': {'default_event_id': self.id},
        }

    def action_view_tables(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Éléments du plan'),
            'res_model': 'eventd.table',
            'view_mode': 'kanban,list,form',
            'domain': [('event_id', '=', self.id)],
            'context': {'default_event_id': self.id},
        }

    def action_auto_assign(self):
        self.ensure_one()
        result = self.auto_assign()
        if result['unplaced']:
            message = _('%(placed)s invités placés, %(unplaced)s sans place : ajoutez des tables.',
                        placed=result['placed'], unplaced=result['unplaced'])
            kind = 'warning'
        else:
            message = _('%s invités placés automatiquement.', result['placed'])
            kind = 'success'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': _('Répartition automatique'), 'message': message,
                       'type': kind, 'sticky': False, 'next': {'type': 'ir.actions.act_window_close'}},
        }

    def action_clear_assignments(self):
        for event in self:
            event.guest_ids.write({'table_id': False})
        return True

    def action_apply_layout(self):
        self.ensure_one()
        self.apply_layout()
        return self.action_open_plan()

    # ------------------------------------------------------------------
    # Répartition automatique
    # ------------------------------------------------------------------
    def _front_sort_key(self):
        """Ordre « devant d'abord » : proche de la scène, sinon le haut de la salle."""
        stage = self.table_ids.filtered(lambda t: t.shape == 'stage')[:1]
        if stage:
            sx, sy = stage.pos_x, stage.pos_y
            return lambda t: ((t.pos_x - sx) ** 2 + (t.pos_y - sy) ** 2, t.id)
        return lambda t: (t.pos_y, t.pos_x, t.id)

    def auto_assign(self):
        """Place les invités sans table selon les règles choisies, en gardant ceux déjà placés."""
        self.ensure_one()
        tables = self.table_ids.filtered('is_seating').sorted(key=self._front_sort_key())
        fill = min(max(self.fill_limit or 100, 10), 100)
        table_data = []
        for table in tables:
            limit = max(1, int(table.seats * fill / 100.0 + 1e-9))
            counts = Counter(g.group_id.id for g in table.guest_ids if g.group_id)
            table_data.append({
                'id': table.id,
                'free': limit - len(table.guest_ids),
                'groups': dict(counts),
            })
        unseated = self.guest_ids.filtered(lambda g: not g.table_id)
        guests = [{'id': g.id, 'group': g.group_id.id or None} for g in unseated]
        assignment, unplaced = plan_assignment(
            guests, table_data, mode=self.rule_group_mode or 'together',
            priority=self.rule_priority_group_id.id or None)
        by_table = {}
        for guest_id, table_id in assignment.items():
            by_table.setdefault(table_id, []).append(guest_id)
        for table_id, guest_ids in by_table.items():
            self.env['eventd.guest'].browse(guest_ids).write({'table_id': table_id})
        return {'placed': len(assignment), 'unplaced': len(unplaced)}

    # ------------------------------------------------------------------
    # Éditeur visuel : données et opérations
    # ------------------------------------------------------------------
    def get_plan_data(self):
        self.ensure_one()

        def guest_dict(guest):
            return {
                'id': guest.id, 'name': guest.name,
                'group_id': guest.group_id.id or False,
                'group_name': guest.group_id.name or '',
                'color': guest.group_id.color if guest.group_id else -1,
            }

        sort_guests = lambda g: (g.group_id.id, g.name)
        tables = []
        for table in self.table_ids.sorted('id'):
            tables.append({
                'id': table.id, 'name': table.name, 'shape': table.shape,
                'is_seating': table.is_seating, 'seats': table.seats,
                'x': table.pos_x, 'y': table.pos_y, 'state': table.state,
                'seated': len(table.guest_ids),
                'guests': [guest_dict(g) for g in table.guest_ids.sorted(sort_guests)],
                **table._get_geometry(),
            })
        unseated = self.guest_ids.filtered(lambda g: not g.table_id)
        room = self.room_id
        return {
            'event': {
                'id': self.id, 'name': self.name, 'date': str(self.date or ''),
                'type_id': self.type_id.id or False,
                'rules': {
                    'group_mode': self.rule_group_mode,
                    'priority_group_id': self.rule_priority_group_id.id or False,
                    'fill_limit': self.fill_limit,
                    'strict_capacity': self.strict_capacity,
                },
            },
            'room': {
                'id': room.id, 'name': room.name, 'width': room.width, 'length': room.length,
                'blocks': [{'id': b.id, 'name': b.name, 'x': b.x, 'y': b.y, 'w': b.w, 'l': b.l}
                           for b in room.block_ids],
            },
            'types': [{'id': t.id, 'name': t.name, 'layout': t.layout}
                      for t in self.env['eventd.event.type'].search([])],
            'all_groups': [{'id': g.id, 'name': g.name, 'color': g.color}
                           for g in self.env['eventd.group'].search([])],
            'tables': tables,
            'unseated': [guest_dict(g) for g in unseated.sorted(sort_guests)],
            'groups': [{'id': g.id, 'name': g.name, 'color': g.color}
                       for g in self.guest_ids.mapped('group_id').sorted('name')],
            'alerts': self._get_alerts(),
            'stats': {
                'guests': self.guests_count, 'seated': self.seated_count,
                'unseated': self.unseated_count, 'seats': self.seats_count,
                'free_seats': self.free_seats, 'occupancy': round(self.occupancy, 1),
            },
        }

    def _unique_element_name(self, shape):
        existing = set(self.table_ids.mapped('name'))
        base = DEFAULT_NAMES.get(shape, 'Élément')
        if shape in DECOR_SHAPES and base not in existing:
            return base
        number = len(self.table_ids.filtered(lambda t: t.shape == shape)) + 1
        if shape in ('round', 'rect'):
            number = len(self.table_ids.filtered(lambda t: t.shape in ('round', 'rect'))) + 1
        while '%s %s' % (base, number) in existing:
            number += 1
        return '%s %s' % (base, number)

    def plan_add_table(self, shape='round', seats=8):
        """Ajoute un élément (table, rangée, zone, décor) à la première place libre."""
        self.ensure_one()
        if shape not in SEATING_SHAPES and shape not in DECOR_SHAPES:
            shape = 'round'
        if shape in DECOR_SHAPES:
            seats = 0
        else:
            default = {'row': 10, 'zone': 50}.get(shape, 8)
            seats = max(1, min(int(seats or default), MAX_SEATS[shape]))
        table = self.env['eventd.table'].create({
            'name': self._unique_element_name(shape), 'event_id': self.id,
            'shape': shape, 'seats': seats,
        })
        geo = table._get_geometry()
        x, y = self._find_free_spot(geo['w'], geo['h'], ignore=table)
        table.write({'pos_x': x, 'pos_y': y})
        return table.id

    def _spot_is_free(self, x, y, w, h, ignore=None, margin=0.0):
        """Le rectangle centré en (x, y) tient-il dans la salle sans toucher un élément ni une zone fermée ?"""
        self.ensure_one()
        room = self.room_id
        if (x - w / 2 < -EPS or y - h / 2 < -EPS
                or x + w / 2 > room.width + EPS or y + h / 2 > room.length + EPS):
            return False
        ignore_id = ignore.id if ignore else None
        for t in self.table_ids:
            if t.id != ignore_id:
                g = t._get_geometry()
                if abs(x - t.pos_x) < (w + g['w']) / 2 + margin and abs(y - t.pos_y) < (h + g['h']) / 2 + margin:
                    return False
        return not any(_overlap(x, y, w, h, b.x + b.w / 2, b.y + b.l / 2, b.w, b.l)
                       for b in room.block_ids)

    def _find_free_spot(self, w, h, ignore=None, margin=0.0, y_min=0.0, fallback=True, prefer=None):
        """Première place libre (de gauche à droite, de haut en bas) pour un rectangle w x h.

        ``prefer`` : position souhaitée (x, y) essayée en premier.
        """
        self.ensure_one()
        room = self.room_id
        if prefer and self._spot_is_free(prefer[0], prefer[1], w, h, ignore, margin):
            return round(prefer[0], 2), round(prefer[1], 2)
        step = 0.5
        y = max(h / 2, y_min + h / 2)
        while y + h / 2 <= room.length + EPS:
            x = w / 2
            while x + w / 2 <= room.width + EPS:
                if self._spot_is_free(x, y, w, h, ignore, margin):
                    return round(x, 2), round(y, 2)
                x += step
            y += step
        if fallback:
            return round(room.width / 2, 2), round(room.length / 2, 2)
        return None

    # ------------------------------------------------------------------
    # Dispositions de départ selon le type d'événement
    # ------------------------------------------------------------------
    def apply_layout(self):
        """Remplace les éléments du plan par la disposition du type choisi."""
        self.ensure_one()
        layout = self.type_id.layout
        if not layout or layout == 'none':
            raise UserError(_(
                "Ce type d'événement n'a pas de disposition prédéfinie : "
                "ajoutez vos éléments à la main sur le plan."))
        self.table_ids.unlink()
        return getattr(self, '_layout_%s' % layout)()

    def _guest_hint(self):
        return len(self.guest_ids) or self.expected_guests or 0

    def _make_element(self, shape, name, x, y, seats=0, rotated=False, size_w=0.0, size_l=0.0):
        return self.env['eventd.table'].create({
            'name': name, 'event_id': self.id, 'shape': shape, 'seats': seats,
            'pos_x': round(x, 2), 'pos_y': round(y, 2), 'rotated': rotated,
            'size_w': size_w, 'size_l': size_l,
        })

    def _place_grid(self, tables, x_min, x_max, y_min, y_max, center_v=True):
        """Range les tables en grille dans la zone donnée ; supprime celles qui n'y tiennent pas.

        ``center_v=False`` colle la grille en haut pour laisser de la place en dessous.
        """
        if not tables:
            return 0
        geo = tables[0]._get_geometry()
        cell_w, cell_h = geo['w'] + 0.5, geo['h'] + 0.3
        avail_w, avail_h = x_max - x_min, y_max - y_min
        cols_max = max(1, int(avail_w // cell_w))
        rows_max = max(1, int(avail_h // cell_h))
        placed = min(len(tables), cols_max * rows_max)
        rows = max(1, math.ceil(placed / cols_max))
        cols = max(1, math.ceil(placed / rows))
        if center_v:
            pitch = min(max(cell_h, avail_h / rows), cell_h * 1.8)
            y0 = y_min + (avail_h - pitch * rows) / 2
        else:
            pitch = cell_h
            y0 = y_min
        x0 = x_min + (avail_w - cols * cell_w) / 2
        for index, table in enumerate(tables[:placed]):
            row, col = divmod(index, cols)
            table.write({'pos_x': round(x0 + cell_w * (col + 0.5), 2),
                         'pos_y': round(y0 + pitch * (row + 0.5), 2)})
        tables[placed:].unlink()
        return placed

    def _layout_result(self, created, needed):
        return {'created': created, 'skipped': max(needed - created, 0)}

    def _layout_banquet(self):
        room = self.room_id
        width, length = room.width, room.length
        per = max(2, min(self.type_id.seats_per_unit or 8, 20))
        guests = self._guest_hint()
        needed = math.ceil(guests / per) if guests else max(2, min(8, int(width * length / 25)))
        self._make_element('stage', _('Scène'), width / 2, 1.2, size_w=round(min(6.0, width * 0.4), 1), size_l=2.0)
        self._make_element('door', _('Entrée'), width / 2, length - 0.25, size_w=1.6, size_l=0.4)
        self._make_element('buffet', _('Buffet'), width - 0.7, length / 2, rotated=True, size_w=3.0, size_l=1.0)
        tables = self.env['eventd.table']
        for number in range(1, needed + 1):
            tables |= self._make_element('round', _('Table %s', number), 0, 0, seats=per)
        placed = self._place_grid(tables, 0.5, width - 1.8, 2.8, length - 1.2, center_v=False)
        bottoms = [t.pos_y + t._get_geometry()['h'] / 2 for t in self.table_ids.filtered('is_seating')]
        grid_bottom = max([2.8] + bottoms)
        centre = ((0.5 + width - 1.8) / 2, (grid_bottom + length - 0.8) / 2)
        spot = self._find_free_spot(4.0, 4.0, margin=0.2, y_min=2.8, fallback=False, prefer=centre)
        if spot:
            self._make_element('dance', _('Piste de danse'), spot[0], spot[1], size_w=4.0, size_l=4.0)
        return self._layout_result(placed, needed)

    def _layout_theatre(self):
        room = self.room_id
        width, length = room.width, room.length
        per = max(2, min(self.type_id.seats_per_unit or 10, 40))
        left, right = math.ceil(per / 2), per // 2
        guests = self._guest_hint()
        self._make_element('stage', _('Scène'), width / 2, 1.2, size_w=round(min(8.0, width * 0.5), 1), size_l=2.0)
        self._make_element('door', _('Entrée'), width / 2, length - 0.25, size_w=1.6, size_l=0.4)
        pitch, y0, y_end, aisle = 0.8, 3.2, length - 1.0, 1.4
        capacity_rows = max(0, int((y_end - y0) // pitch) + 1)
        needed = math.ceil(guests / per) if guests else capacity_rows
        width_left, width_right = left * 0.55 + 0.2, right * 0.55 + 0.2
        for index in range(min(needed, capacity_rows)):
            y = y0 + index * pitch
            self._make_element('row', _('Rangée %s G', index + 1),
                               width / 2 - aisle / 2 - width_left / 2, y, seats=left)
            if right:
                self._make_element('row', _('Rangée %s D', index + 1),
                                   width / 2 + aisle / 2 + width_right / 2, y, seats=right)
        return self._layout_result(min(needed, capacity_rows), needed)

    def _layout_meeting(self):
        room = self.room_id
        width, length = room.width, room.length
        per = max(2, min(self.type_id.seats_per_unit or 12, 20))
        guests = self._guest_hint()
        needed = math.ceil(guests / per) if guests else 1
        self._make_element('screen', _('Écran'), width / 2, 0.4, size_w=round(min(4.0, width * 0.4), 1), size_l=0.3)
        self._make_element('door', _('Entrée'), width / 2, length - 0.25, size_w=1.6, size_l=0.4)
        tables = self.env['eventd.table']
        for number in range(1, needed + 1):
            tables |= self._make_element('rect', _('Table %s', number), 0, 0, seats=per)
        placed = self._place_grid(tables, 0.5, width - 0.5, 1.2, length - 1.2)
        return self._layout_result(placed, needed)

    def _layout_concert(self):
        room = self.room_id
        width, length = room.width, room.length
        guests = self._guest_hint()
        self._make_element('stage', _('Scène'), width / 2, 1.7, size_w=round(width * 0.6, 1), size_l=3.0)
        self._make_element('door', _('Entrée'), width / 2, length - 0.25, size_w=1.6, size_l=0.4)
        self._make_element('bar', _('Bar'), 2.0, length - 0.7, size_w=3.0, size_l=1.0)
        zone_w = round(width - 2.0, 1)
        zone_l = round(length - 3.8 - 1.6, 1)
        if zone_w >= 2 and zone_l >= 2:
            seats = max(1, min(max(guests, int(zone_w * zone_l * 2)), MAX_SEATS['zone']))
            self._make_element('zone', _('Fosse (debout)'), width / 2, 3.8 + zone_l / 2,
                               seats=seats, size_w=zone_w, size_l=zone_l)
            return self._layout_result(1, 1)
        return self._layout_result(0, 1)

    # ------------------------------------------------------------------
    # Événement d'exemple pour la démonstration
    # ------------------------------------------------------------------
    @api.model
    def create_demo_event(self):
        Group = self.env['eventd.group']

        def group(name, color):
            return Group.search([('name', '=', name)], limit=1) or Group.create(
                {'name': name, 'color': color})

        families_b = group('Famille de la mariée', 0)
        families_g = group('Famille du marié', 1)
        friends = group('Amis', 2)
        colleagues = group('Collègues', 3)
        neighbours = group('Voisins', 4)
        vip = group("Invités d'honneur", 5)

        wedding = self.env['eventd.event.type'].search([('layout', '=', 'banquet')], limit=1)
        room = self.env['eventd.room'].create(
            {'name': 'Salle des fêtes (exemple)', 'width': 20.0, 'length': 12.0})
        event = self.create({
            'name': 'Mariage de Sarra et Ahmed (exemple)', 'room_id': room.id,
            'type_id': wedding.id or False,
        })
        people = [
            (families_b, ['Leila Ben Salah', 'Karim Ben Salah', 'Nadia Ben Salah', 'Omar Ben Salah',
                          'Amel Ben Salah', 'Youssef Ben Salah', 'Ines Ben Salah', 'Hedi Ben Salah']),
            (families_g, ['Slim Trabelsi', 'Rim Trabelsi', 'Fares Trabelsi', 'Hela Trabelsi',
                          'Walid Trabelsi', 'Salma Trabelsi', 'Mehdi Trabelsi', 'Dorra Trabelsi']),
            (friends, ['Amine Gharbi', 'Yasmine Jlassi', 'Skander Mejri', 'Ons Hamdi',
                       'Bilel Chaabane', 'Marwa Dridi', 'Aymen Karray', 'Chaima Zouari',
                       'Rached Mansouri', 'Eya Belhaj']),
            (colleagues, ['Hatem Sassi', 'Nour Maatoug', 'Rania Khelifi', 'Zied Bouazizi',
                          'Sonia Gaddour', 'Anis Hajji']),
            (neighbours, ['Fatma Riahi', 'Taher Riahi', 'Lotfi Ayari']),
            (vip, ['Dr Mongi Cherif', 'Latifa Cherif', 'Pr Habib Cherif']),
        ]
        self.env['eventd.guest'].create([
            {'name': name, 'event_id': event.id, 'group_id': grp.id}
            for grp, names in people for name in names])
        if wedding:
            event.apply_layout()
        return event.action_open_plan()
