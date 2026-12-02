from datetime import timedelta

from odoo import _, api, fields, models


class WasteAction(models.Model):
    _name = 'waste.action'
    _description = 'Action corrective'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'deadline, id desc'

    name = fields.Char(string='Action', required=True, tracking=True)
    report_ids = fields.Many2many(
        'waste.report', 'waste_action_report_rel', 'action_id', 'report_id',
        string='Déclarations liées')
    cause = fields.Text(string='Cause identifiée')
    description = fields.Text(string='Description')
    owner_id = fields.Many2one(
        'res.users', string='Responsable', required=True, tracking=True,
        default=lambda self: self.env.user)
    deadline = fields.Date(string='Échéance', required=True, tracking=True)
    state = fields.Selection(
        [('todo', 'À faire'), ('in_progress', 'En cours'), ('done', 'Clôturée'), ('cancelled', 'Annulée')],
        string='Statut', default='todo', tracking=True, required=True)
    result = fields.Text(string='Résultat')
    company_id = fields.Many2one(
        'res.company', string='Société', required=True, default=lambda self: self.env.company)
    is_late = fields.Boolean(string='En retard', compute='_compute_is_late')

    @api.depends('deadline', 'state')
    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.is_late = bool(rec.deadline and rec.deadline < today and rec.state in ('todo', 'in_progress'))

    def action_start(self):
        self.filtered(lambda r: r.state == 'todo').write({'state': 'in_progress'})

    def action_done(self):
        self.write({'state': 'done'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    @api.model
    def _cron_deadline_reminders(self):
        """Rappel 3 jours avant l'échéance et le jour de l'expiration."""
        today = fields.Date.context_today(self)
        soon = today + timedelta(days=3)
        actions = self.search([
            ('state', 'in', ('todo', 'in_progress')),
            '|', ('deadline', '=', soon), ('deadline', '=', today),
        ])
        for action in actions:
            summary = (_("Action corrective à échéance aujourd'hui")
                       if action.deadline == today else _('Action corrective à échéance dans 3 jours'))
            action.activity_schedule(
                'mail.mail_activity_data_todo', user_id=action.owner_id.id,
                date_deadline=action.deadline, summary=summary)
