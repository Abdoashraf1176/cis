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
        string='المستحقات المتأخرة',
        domain=[('is_overdue', '=', True)]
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

    @api.depends('collection_ids.is_paid', 'collection_ids.year', 'collection_ids.month')
    def _compute_unpaid_months(self):
        from datetime import date
        today = date.today()
        for record in self:
            record.unpaid_months_count = len(
                record.collection_ids.filtered(
                    lambda c: not c.is_paid and (
                        c.year < today.year or
                        (c.year == today.year and int(c.month or 0) <= today.month)
                    )
                )
            )

    @api.model
    def _cron_create_monthly_collections(self):
        """
        ينفَّذ كل يوم — يعمل فعلياً يوم 1 من كل شهر فقط.
        ينشئ سجل تحصيل للشهر الحالي لكل وحدة لم تدفع بعد.
        """
        import logging
        _log = logging.getLogger(__name__)

        today = fields.Date.today()
        if today.day != 1:
            return

        year = today.year
        month = str(today.month)

        units = self.search([])
        created = 0
        skipped = 0

        for unit in units:
            # تخطي الوحدات اللي عندها سجل للشهر ده (مدفوع أو لا) - unique constraint
            exists = self.env['unit.collection'].search([
                ('unit_id', '=', unit.id),
                ('year', '=', year),
                ('month', '=', month),
            ], limit=1)

            if exists:
                skipped += 1
                continue

            self.env['unit.collection'].create({
                'unit_id': unit.id,
                'year': year,
                'month': month,
                'amount_paid': 0.0,
                'is_paid': False,
            })
            created += 1

        _log.info(
            'CIS Monthly Cron: %d collection records created, %d skipped — %s/%d',
            created, skipped, month, year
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
        string='مدفوع؟', readonly=True
    )

    is_overdue = fields.Boolean(
        string='متأخر',
        compute='_compute_is_overdue',
        search='_search_is_overdue',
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

    @api.depends('year', 'month', 'is_paid')
    def _compute_is_overdue(self):
        from datetime import date
        today = date.today()
        for rec in self:
            if rec.is_paid:
                rec.is_overdue = False
                continue
            month_int = int(rec.month) if rec.month else 0
            # متأخر فقط لو الشهر عدى فعلاً (مش الشهر الجاي)
            rec.is_overdue = (
                rec.year < today.year or
                (rec.year == today.year and month_int <= today.month)
            )

    def _search_is_overdue(self, operator, value):
        """يتيح استخدام is_overdue في domains رغم أنه non-stored"""
        from datetime import date
        today = date.today()
        past_months = [str(m) for m in range(1, today.month + 1)]
        future_months = [str(m) for m in range(today.month + 1, 13)]

        want_overdue = (operator == '=' and value) or (operator == '!=' and not value)

        if want_overdue:
            return [
                ('is_paid', '=', False),
                '|',
                ('year', '<', today.year),
                '&', ('year', '=', today.year), ('month', 'in', past_months),
            ]
        else:
            return [
                '|',
                ('is_paid', '=', True),
                '|',
                ('year', '>', today.year),
                '&', ('year', '=', today.year), ('month', 'in', future_months or ['0']),
            ]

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
