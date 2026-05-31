# -*- coding: utf-8 -*-
from odoo import models, fields, api


class CompoundBuilding(models.Model):
    _name = 'compound.building'
    _description = 'العمارة'

    name = fields.Char(string='اسم العمارة', required=True)
    code = fields.Char(string='كود العمارة')

    floor_ids = fields.One2many(
        'compound.floor',
        'building_id',
        string='الأدوار'
    )
    elevator_table = fields.One2many('elevator.code', 'building_id', string='شفرات الاسانسير')
