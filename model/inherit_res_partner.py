# -*- coding: utf-8 -*-
from odoo import models, fields, api


class ResPartner(models.Model):
    _inherit = 'res.partner'

    building_id = fields.Many2one(
        'compound.building',
        string='العمارة'
    )

    floor_id = fields.Many2one(
        'compound.floor',
        string='الدور',
        domain="[('building_id', '=', building_id)]"
    )

    unit_ids = fields.One2many(
        'compound.unit',
        'partner_id',
        string='الوحدات'
    )

    resident_type = fields.Selection([
        ('owner', 'مالك'),
        ('tenant', 'مستأجر'),
    ], string='نوع الساكن')

    partner_key = fields.Char(
        string='مفتاح الشريك',
    )

    # حقول إحصائية
    total_units = fields.Integer(
        string='عدد الوحدات',
        compute='_compute_total_units',
        store=True
    )

    total_collections = fields.Float(
        string='إجمالي التحصيلات',
        compute='_compute_total_collections'
    )
    elevator_table = fields.One2many('elevator.code', 'partner_id', string='شفرات الاسانسير')

    @api.depends('unit_ids')
    def _compute_total_units(self):
        for rec in self:
            rec.total_units = len(rec.unit_ids)

    @api.depends('unit_ids.total_collections')
    def _compute_total_collections(self):
        for rec in self:
            rec.total_collections = sum(rec.unit_ids.mapped('total_collections'))
