from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EventdGuest(models.Model):
    _name = 'eventd.guest'
    _description = 'Invité'
    _order = 'event_id, group_id, name'

    name = fields.Char(string='Invité', required=True)
    event_id = fields.Many2one(
        'eventd.event', string='Événement', required=True, ondelete='cascade', index=True)
    group_id = fields.Many2one('eventd.group', string='Groupe', ondelete='set null')
    color = fields.Integer(related='group_id.color', string='Couleur du groupe')
    table_id = fields.Many2one(
        'eventd.table', string='Table', ondelete='set null', index=True,
        domain="[('event_id', '=', event_id), ('is_seating', '=', True)]")
    note = fields.Char(string='Remarque')

    @api.constrains('table_id', 'event_id')
    def _check_table(self):
        for guest in self.filtered('table_id'):
            table = guest.table_id
            if table.event_id != guest.event_id:
                raise ValidationError(_(
                    "%(table)s n'appartient pas à l'événement de l'invité %(guest)s.",
                    table=table.name, guest=guest.name))
            if not table.is_seating:
                raise ValidationError(_(
                    "%(table)s est un élément de décor : on ne peut pas y placer d'invité.",
                    table=table.name))
            if not table.event_id.strict_capacity:
                continue
            seated = self.env['eventd.guest'].search_count([('table_id', '=', table.id)])
            if seated > table.seats:
                raise ValidationError(_(
                    '%(table)s est pleine (%(seats)s places) : %(guest)s ne peut pas y être placé.',
                    table=table.name, seats=table.seats, guest=guest.name))
