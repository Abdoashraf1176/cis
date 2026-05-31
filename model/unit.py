# -*- coding: utf-8 -*-
from odoo import models, fields, api


class CompoundUnit(models.Model):
    _name = 'compound.unit'
    _description = 'الشقة'
    _rec_name = 'unit_key'

    name = fields.Char(string='رقم الشقة', required=True)

    floor_id = fields.Many2one(
        'compound.floor',
        string='الدور',
        required=True,
        ondelete='cascade'
    )

    building_id = fields.Many2one(
        related='floor_id.building_id',
        store=True,
        readonly=True
    )

    area = fields.Float(string='المساحة')

    status = fields.Selection([
        ('available', 'متاحة'),
        ('occupied', 'مشغولة'),
    ], default='available', string='الحالة')

    # علاقة بالشريك (المالك/الساكن)
    partner_id = fields.Many2one(
        'res.partner',
        string='المالك/الساكن',
        ondelete='restrict'
    )

    # جدول التحصيلات الشهرية
    collection_ids = fields.One2many(
        'unit.collection',
        'unit_id',
        string='التحصيلات'
    )
    late_collection_ids = fields.One2many(
        'unit.collection',
        'unit_id',
        string='التحصيلات',
        domain=[('is_paid', '=', False)]

    )

    # حقول إحصائية
    total_collections = fields.Float(
        string='إجمالي التحصيلات',
        compute='_compute_total_collections',
        store=True
    )

    unpaid_months_count = fields.Integer(
        string='عدد الأشهر غير المدفوعة',
        compute='_compute_unpaid_months',
        store=True
    )
    elevator_table = fields.One2many('elevator.code', 'unit_id', string='شفرات الاسانسير')
    unit_key = fields.Char(
        string='مفتاح الوحدة',
        compute='_compute_partner_key',
        store=True,
        readonly=True
    )

    @api.depends('building_id.name', 'name')
    def _compute_partner_key(self):
        for rec in self:
            if rec.name and rec.building_id:
                rec.unit_key = rec.name + " - " + rec.building_id.name

    @api.depends('collection_ids.amount_paid')
    def _compute_total_collections(self):
        for record in self:
            record.total_collections = sum(
                record.collection_ids.filtered(lambda c: c.is_paid).mapped('amount_paid')
            )

    @api.depends('collection_ids.is_paid')
    def _compute_unpaid_months(self):
        for record in self:
            record.unpaid_months_count = len(
                record.collection_ids.filtered(lambda c: not c.is_paid)
            )


class UnitCollection(models.Model):
    _name = 'unit.collection'
    _description = 'تحصيلات الشقة'
    _order = 'year desc, month'

    unit_id = fields.Many2one(
        'compound.unit',
        string='الشقة',
        required=True,
        ondelete='cascade'
    )

    partner_id = fields.Many2one(
        related='unit_id.partner_id',
        string='المالك/الساكن',
        store=True,
        readonly=True
    )

    year = fields.Integer(
        string='السنة',
        required=True
    )

    month = fields.Selection([
        ('1', 'يناير'),
        ('2', 'فبراير'),
        ('3', 'مارس'),
        ('4', 'أبريل'),
        ('5', 'مايو'),
        ('6', 'يونيو'),
        ('7', 'يوليو'),
        ('8', 'أغسطس'),
        ('9', 'سبتمبر'),
        ('10', 'أكتوبر'),
        ('11', 'نوفمبر'),
        ('12', 'ديسمبر'),
    ], string='الشهر', required=True)

    amount_paid = fields.Float(string='المبلغ المدفوع')

    is_paid = fields.Boolean(
        string='مدفوع؟',
    )
    to_pay = fields.Boolean(
        string='ادفع',
    )
    payment_date = fields.Date(string='تاريخ الدفع')

    notes = fields.Text(string='ملاحظات')
    invoice_id = fields.Many2one('account.move')
    amount_to_pay = fields.Float('المبلغ المطلوب', compute='_compute_amount_to_pay')

    def _compute_is_paid(self):
        for record in self:
            record.is_paid = bool(record.amount_paid and record.amount_paid > 0)

    _sql_constraints = [
        ('unique_unit_year_month',
         'UNIQUE(unit_id, year, month)',
         'لا يمكن تكرار نفس الشهر والسنة لنفس الشقة!')
    ]

    @api.onchange('year')
    def _compute_amount_to_pay(self):
        for record in self:
            if not record.is_paid:
                if record.year <= 2018:
                    record.amount_to_pay = 50
                elif record.year <= 2020:
                    record.amount_to_pay = 100
                elif record.year <= 2022:
                    record.amount_to_pay = 150
                elif record.year <= 2022:
                    record.amount_to_pay = 150
                elif record.year <= 2025:
                    record.amount_to_pay = 200
                elif record.year > 2025:
                    record.amount_to_pay = 300
                else:
                    record.amount_to_pay = 0
            else:
                record.amount_to_pay = 0
