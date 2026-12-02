from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class WasteReport(models.Model):
    _name = 'waste.report'
    _description = 'Déclaration de perte'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'incident_date desc, id desc'

    name = fields.Char(string='Référence', readonly=True, copy=False, default='Nouveau')
    state = fields.Selection(
        [('draft', 'Brouillon'), ('submitted', 'Soumise'),
         ('approved', 'Approuvée'), ('rejected', 'Refusée')],
        string='État', default='draft', tracking=True, copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', string='Société', required=True, default=lambda self: self.env.company)
    product_id = fields.Many2one(
        'product.product', string='Produit', required=True, tracking=True,
        domain="[('is_storable', '=', True)]")
    qty = fields.Float(string='Quantité', required=True, digits='Product Unit', tracking=True)
    uom_id = fields.Many2one(
        'uom.uom', string='Unité', related='product_id.uom_id', readonly=True)
    lot_id = fields.Many2one(
        'stock.lot', string='Lot / N° de série',
        domain="[('product_id', '=', product_id)]")
    location_id = fields.Many2one(
        'stock.location', string='Emplacement', required=True,
        domain="[('usage', '=', 'internal')]")
    reason_id = fields.Many2one('waste.reason', string='Motif', required=True, tracking=True)
    incident_date = fields.Date(
        string="Date de l'incident", required=True, default=fields.Date.context_today)
    report_date = fields.Datetime(
        string='Date de déclaration', default=fields.Datetime.now, readonly=True, copy=False)
    comment = fields.Text(string='Commentaire')
    photo_ids = fields.Many2many(
        'ir.attachment', 'waste_report_attachment_rel', 'report_id', 'attachment_id',
        string='Photos')
    reporter_id = fields.Many2one(
        'res.users', string='Déclarant', default=lambda self: self.env.user,
        readonly=True, required=True)
    approver_id = fields.Many2one('res.users', string='Validé par', readonly=True, copy=False)
    first_approver_id = fields.Many2one(
        'res.users', string='Première validation', readonly=True, copy=False)
    decision_comment = fields.Text(string='Commentaire du responsable', copy=False)
    unit_cost = fields.Monetary(
        string='Coût unitaire', currency_field='currency_id', readonly=True, copy=False)
    total_cost = fields.Monetary(
        string='Coût total', currency_field='currency_id',
        compute='_compute_total_cost', store=True)
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', string='Devise', readonly=True)
    move_id = fields.Many2one('stock.move', string='Mouvement de stock', readonly=True, copy=False)
    action_ids = fields.Many2many(
        'waste.action', 'waste_action_report_rel', 'report_id', 'action_id',
        string='Actions correctives')
    action_count = fields.Integer(compute='_compute_action_count')

    @api.depends('qty', 'unit_cost', 'product_id', 'state')
    def _compute_total_cost(self):
        for rec in self:
            cost = rec.unit_cost if rec.state == 'approved' else rec.product_id.standard_price
            rec.total_cost = rec.qty * (cost or 0.0)

    @api.depends('action_ids')
    def _compute_action_count(self):
        for rec in self:
            rec.action_count = len(rec.action_ids)

    @api.constrains('qty')
    def _check_qty(self):
        for rec in self:
            if rec.qty <= 0:
                raise ValidationError(_('La quantité doit être strictement positive.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nouveau') == 'Nouveau':
                vals['name'] = self.env['ir.sequence'].next_by_code('waste.report') or 'Nouveau'
        return super().create(vals_list)

    def write(self, vals):
        locked = {'product_id', 'qty', 'lot_id', 'location_id', 'reason_id', 'incident_date'}
        if locked & set(vals):
            for rec in self:
                if rec.state in ('approved', 'rejected'):
                    raise UserError(_('Une déclaration validée ou refusée ne peut plus être modifiée.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.state != 'draft' for rec in self):
            raise UserError(_('Seules les déclarations en brouillon peuvent être supprimées.'))
        return super().unlink()

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def _check_available_qty(self):
        for rec in self:
            domain = [('product_id', '=', rec.product_id.id), ('location_id', '=', rec.location_id.id)]
            if rec.lot_id:
                domain.append(('lot_id', '=', rec.lot_id.id))
            available = sum(self.env['stock.quant'].search(domain).mapped('quantity'))
            if rec.qty > available:
                raise UserError(_(
                    'Quantité indisponible à %(loc)s : %(avail)s en stock pour %(qty)s déclarés.',
                    loc=rec.location_id.display_name, avail=available, qty=rec.qty))

    def action_submit(self):
        for rec in self:
            if rec.state != 'draft':
                continue
            if rec.reason_id.requires_photo and not rec.photo_ids:
                raise UserError(_('Le motif « %s » exige au moins une photo.', rec.reason_id.name))
            rec._check_available_qty()
            rec.write({'state': 'submitted', 'report_date': fields.Datetime.now()})
            managers = self.env.ref('waste_radar.group_waste_manager').user_ids
            for manager in managers - rec.reporter_id:
                rec.activity_schedule(
                    'mail.mail_activity_data_todo', user_id=manager.id,
                    summary=_('Déclaration de perte à valider'))

    def _second_validation_threshold(self):
        value = self.env['ir.config_parameter'].sudo().get_param(
            'waste_radar.second_validation_threshold', '0')
        try:
            return float(value)
        except ValueError:
            return 0.0

    def action_approve(self):
        threshold = self._second_validation_threshold()
        for rec in self:
            if rec.state != 'submitted':
                continue
            if rec.reporter_id == self.env.user and not self.env.is_superuser():
                raise UserError(_('Vous ne pouvez pas valider votre propre déclaration.'))
            total = rec.qty * rec.product_id.standard_price
            if threshold and total > threshold:
                if not rec.first_approver_id:
                    rec.first_approver_id = self.env.user
                    rec.message_post(body=_('Première validation effectuée : seconde validation requise.'))
                    continue
                if rec.first_approver_id == self.env.user:
                    raise UserError(_('La seconde validation doit être faite par un autre responsable.'))
            rec._finalize_approval()

    def _finalize_approval(self):
        self.ensure_one()
        self._check_available_qty()
        self.unit_cost = self.product_id.standard_price
        move = self._create_stock_move()
        self.write({
            'state': 'approved',
            'approver_id': self.env.user.id,
            'move_id': move.id,
        })
        self.activity_ids.action_done()

    def action_reject(self):
        for rec in self:
            if rec.state != 'submitted':
                continue
            if not rec.decision_comment:
                raise UserError(_('Un commentaire est obligatoire pour refuser une déclaration.'))
            rec.write({'state': 'rejected', 'approver_id': self.env.user.id})
            rec.activity_ids.action_done()

    def action_request_complement(self):
        for rec in self:
            if rec.state != 'submitted':
                continue
            if not rec.decision_comment:
                raise UserError(_('Un commentaire est obligatoire pour demander un complément.'))
            rec.write({'state': 'draft', 'first_approver_id': False})
            rec.activity_ids.action_done()
            rec.message_post(
                body=_('Complément demandé : %s', rec.decision_comment),
                partner_ids=rec.reporter_id.partner_id.ids)

    def action_set_draft(self):
        self.filtered(lambda r: r.state == 'rejected').write({'state': 'draft'})

    # ------------------------------------------------------------------
    # Stock
    # ------------------------------------------------------------------
    def _get_loss_location(self):
        self.ensure_one()
        param = self.env['ir.config_parameter'].sudo().get_param('waste_radar.loss_location_id')
        if param and param.isdigit():
            location = self.env['stock.location'].browse(int(param)).exists()
            if location:
                return location
        location = self.env['stock.location'].search([
            ('scrap_location', '=', True),
            ('company_id', 'in', [self.company_id.id, False]),
        ], limit=1)
        if not location:
            raise UserError(_("Aucun emplacement de pertes n'est configuré (Inventaire > Configuration)."))
        return location

    def _create_stock_move(self):
        self.ensure_one()
        dest = self._get_loss_location()
        move = self.env['stock.move'].create({
            'product_id': self.product_id.id,
            'product_uom_qty': self.qty,
            'product_uom': self.product_id.uom_id.id,
            'location_id': self.location_id.id,
            'location_dest_id': dest.id,
            'company_id': self.company_id.id,
            'origin': self.name,
            'reference': self.name,
            'move_line_ids': [Command.create({
                'product_id': self.product_id.id,
                'quantity': self.qty,
                'product_uom_id': self.product_id.uom_id.id,
                'location_id': self.location_id.id,
                'location_dest_id': dest.id,
                'lot_id': self.lot_id.id,
                'company_id': self.company_id.id,
            })],
        })
        move._action_confirm()
        move.picked = True
        move._action_done()
        return move

    def action_view_actions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Actions correctives'),
            'res_model': 'waste.action',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.action_ids.ids)],
            'context': {'default_report_ids': [Command.set(self.ids)]},
        }
