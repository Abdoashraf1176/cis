# -*- coding: utf-8 -*-
from odoo import models, fields, api


class AccountMove(models.Model):
    _inherit = 'account.move'

    unit_id = fields.Many2one(
        'compound.unit',
        string='الوحدة',
        tracking=True,
        help='اختر الوحدة لجلب المالك والمستحقات تلقائياً'
    )
    treasury_id = fields.Many2one(
        'compound.treasury',
        string='الخزنة',
        tracking=True,
        index=True,
    )
    payment_method = fields.Selection([
        ('cash', 'كاش'),
        ('bank', 'بنك / تحويل'),
    ], string='طريقة الدفع', tracking=True)
    transfer_number = fields.Char(string='رقم التحويل / الشيك')
    treasury_notes = fields.Text(string='ملاحظات الخزنة')
    treasury_name = fields.Char(related='treasury_id.name', store=False)
    partner_id = fields.Many2one(
        'res.partner',
        string='Partner',
        related='unit_id.partner_id',
        store=True,  # ← THIS is the critical fix
        readonly=False,
        tracking=True,
        inverse='_inverse_partner_id',
        check_company=True,
        change_default=True,
        index=True,
        ondelete='restrict',
    )

    total_overdue = fields.Float(
        string='إجمالي المتأخرات',
        compute='_compute_total_overdue',
        store=True
    )

    overdue_months_count = fields.Integer(
        string='عدد الأشهر المتأخرة',
        compute='_compute_overdue_months',
        store=True
    )
    collection_ids = fields.One2many(
        'unit.collection',
        'invoice_id',
        related='unit_id.late_collection_ids',
        string='المستحقات المتأخرة',
    )

    @api.onchange('unit_id')
    def _compute_partner_id(self):
        for record in self:
            record.partner_id = record.partner_id.id

    @api.depends('collection_ids.amount_to_pay')
    def _compute_total_overdue(self):
        for record in self:
            record.total_overdue = sum(record.collection_ids.mapped('amount_to_pay'))

    @api.depends('collection_ids')
    def _compute_overdue_months(self):
        for record in self:
            record.overdue_months_count = len(record.collection_ids)

    def action_create_invoice_lines_from_overdue(self):
        invoice_lines = []
        for overdue in self.collection_ids:
            product = self.env['product.product'].search([
                ('name', '=', 'رسوم صيانة'), ('list_price', '=', overdue.amount_to_pay)
            ], limit=1)
            if overdue.amount_to_pay > 0 and overdue.to_pay:
                invoice_lines.append((0, 0, {
                    'product_id': product.id,
                    'name': f"رسوم صيانة - {overdue.month}/{overdue.year}",
                    'quantity': 1,
                    'price_unit': product.list_price,
                    'collection_id': overdue.id,
                    # 'tax_ids': [(6, 0, product.taxes_id.ids)],
                }))

        if invoice_lines:
            self.write({'invoice_line_ids': invoice_lines})
            return {
                'type': 'ir.actions.client',
                'tag': 'reload',
            }

        else:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'تنبيه',
                    'message': 'لا توجد مبالغ محددة للإضافة',
                    'type': 'warning',
                    'sticky': False,
                }
            }

    def action_post(self):
        res = super(AccountMove, self).action_post()
        for rec in self:
            for line in rec.invoice_line_ids:
                if line.collection_id:
                    line.collection_id.amount_paid = line.price_unit
                    line.collection_id.is_paid = True
                    line.collection_id.invoice_id = line.move_id.id
                    line.collection_id.payment_date = line.move_id.invoice_date

        return res


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    collection_id = fields.Many2one('unit.collection')
