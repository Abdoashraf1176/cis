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

    elevator_count = fields.Integer(
        string='عدد الكارتات',
        compute='_compute_elevator_count',
    )

    @api.depends('unit_ids')
    def _compute_total_units(self):
        for rec in self:
            rec.total_units = len(rec.unit_ids)

    @api.depends('unit_ids.total_collections')
    def _compute_total_collections(self):
        for rec in self:
            rec.total_collections = sum(rec.unit_ids.mapped('total_collections'))

    @api.depends('elevator_table')
    def _compute_elevator_count(self):
        for rec in self:
            rec.elevator_count = len(rec.elevator_table)

    def action_view_units(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'وحدات {self.name}',
            'res_model': 'compound.unit',
            'view_mode': 'list,form',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }

    def action_view_collections(self):
        self.ensure_one()
        unit_ids = self.unit_ids.ids
        return {
            'type': 'ir.actions.act_window',
            'name': f'تحصيلات {self.name}',
            'res_model': 'unit.collection',
            'view_mode': 'list',
            'domain': [('unit_id', 'in', unit_ids)],
        }

    def action_view_elevator_cards(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'كارتات {self.name}',
            'res_model': 'elevator.code',
            'view_mode': 'list',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }
