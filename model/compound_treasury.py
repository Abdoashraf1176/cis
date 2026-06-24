# -*- coding: utf-8 -*-
from odoo import models, fields


class CompoundTreasury(models.Model):
    _name = 'compound.treasury'
    _description = 'خزنة'
    _order = 'sequence, id'
    _rec_name = 'name'

    name = fields.Char(string='الاسم', required=True)
    sequence = fields.Integer(default=10)
    color = fields.Integer(default=0)

    invoice_ids = fields.One2many('account.move', 'treasury_id', string='الفواتير')
    invoice_count = fields.Integer(compute='_compute_stats', string='عدد الفواتير')
    total_amount = fields.Float(compute='_compute_stats', string='الإجمالي')

    def _compute_stats(self):
        for rec in self:
            posted = rec.invoice_ids.filtered(lambda m: m.state == 'posted')
            rec.invoice_count = len(posted)
            rec.total_amount = sum(posted.mapped('amount_total'))

    def action_view_invoices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'فواتير {self.name}',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('treasury_id', '=', self.id), ('state', '=', 'posted')],
            'context': {'default_treasury_id': self.id},
        }
