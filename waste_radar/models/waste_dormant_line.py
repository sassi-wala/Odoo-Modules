from datetime import timedelta

from odoo import api, fields, models


class WasteDormantLine(models.Model):
    _name = 'waste.dormant.line'
    _description = 'Ligne de stock dormant'
    _order = 'value desc, id'

    snapshot_date = fields.Date(string='Date du calcul', required=True, index=True)
    company_id = fields.Many2one('res.company', string='Société', required=True)
    product_id = fields.Many2one('product.product', string='Produit', required=True, index=True)
    categ_id = fields.Many2one('product.category', string='Catégorie', related='product_id.categ_id', store=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / N° de série')
    location_id = fields.Many2one('stock.location', string='Emplacement', required=True)
    warehouse_id = fields.Many2one('stock.warehouse', string='Entrepôt')
    qty = fields.Float(string='Quantité', digits='Product Unit')
    last_move_date = fields.Date(string='Dernier mouvement sortant')
    age_days = fields.Integer(string='Ancienneté (jours)')
    value = fields.Monetary(string='Valeur immobilisée', currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Devise')
    bucket = fields.Selection(
        [('60', '60 à 89 jours'), ('90', '90 à 179 jours'), ('180', '180 jours et plus'),
         ('other', 'Autre')],
        string="Tranche d'âge")
    expiry_soon = fields.Boolean(string='Péremption proche')

    @api.model
    def _get_default_days(self):
        value = self.env['ir.config_parameter'].sudo().get_param('waste_radar.dormant_days', '90')
        try:
            return int(value)
        except ValueError:
            return 90

    @api.model
    def _get_bucket(self, age):
        if age >= 180:
            return '180'
        if age >= 90:
            return '90'
        if age >= 60:
            return '60'
        return 'other'

    @api.model
    def _cron_compute_dormant(self):
        today = fields.Date.context_today(self)
        default_days = self._get_default_days()
        # Une seule « photo » par jour : on remplace celle du jour si elle existe.
        self.search([('snapshot_date', '=', today)]).unlink()

        quants = self.env['stock.quant'].search([
            ('location_id.usage', '=', 'internal'),
            ('quantity', '>', 0),
            ('product_id.is_storable', '=', True),
        ])
        vals_list = []
        for quant in quants:
            product = quant.product_id
            threshold = product.categ_id.waste_dormant_days or default_days
            last_move = self.env['stock.move.line'].search([
                ('product_id', '=', product.id),
                ('location_id', '=', quant.location_id.id),
                ('state', '=', 'done'),
            ], order='date desc', limit=1)
            last_date = (last_move.date.date() if last_move
                         else (quant.in_date.date() if quant.in_date else today))
            age = (today - last_date).days
            if age < threshold:
                continue
            expiry_soon = False
            if quant.lot_id and 'expiration_date' in quant.lot_id._fields and quant.lot_id.expiration_date:
                expiry_soon = quant.lot_id.expiration_date.date() <= today + timedelta(days=30)
            vals_list.append({
                'snapshot_date': today,
                'company_id': quant.company_id.id,
                'product_id': product.id,
                'lot_id': quant.lot_id.id,
                'location_id': quant.location_id.id,
                'warehouse_id': quant.location_id.warehouse_id.id,
                'qty': quant.quantity,
                'last_move_date': last_date,
                'age_days': age,
                'value': quant.quantity * product.standard_price,
                'bucket': self._get_bucket(age),
                'expiry_soon': expiry_soon,
            })
        self.create(vals_list)
        return True
