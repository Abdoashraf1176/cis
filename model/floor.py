from odoo import models, fields, api


class CompoundFloor(models.Model):
    _name = 'compound.floor'
    _description = 'الدور'

    name = fields.Char(string='اسم الدور', required=True)
    number = fields.Integer(string='رقم الدور')

    building_id = fields.Many2one(
        'compound.building',
        string='العمارة',
        required=True,
        ondelete='cascade'
    )

    unit_ids = fields.One2many(
        'compound.unit',
        'floor_id',
        string='الشقق'
    )
    elevator_table = fields.One2many('elevator.code', 'floor_id', string='شفرات الاسانسير')
