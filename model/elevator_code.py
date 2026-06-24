from odoo import models, fields, api


class ElevatorCode(models.Model):
    _name = 'elevator.code'
    _description = 'Elevator Code'
    _rec_name = 'code'

    code = fields.Char(string="رقم الكارتة", required=True)
    unit_id = fields.Many2one('compound.unit', string="الوحدة")
    floor_id = fields.Many2one('compound.floor', string="الدور")
    building_id = fields.Many2one('compound.building', string="العمارة")
    partner_id = fields.Many2one('res.partner', string="المالك / الساكن")
    is_security = fields.Boolean(string="أمن", default=False)
    notes = fields.Char(string="ملاحظات")
    active = fields.Boolean(string='نشط', default=True)
