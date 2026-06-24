# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import ValidationError
from dateutil.relativedelta import relativedelta


class CompoundTreasuryDashboard(models.TransientModel):
    _name = 'compound.treasury.dashboard'
    _description = 'لوحة تحكم الخزن'

    period = fields.Selection([
        ('week', 'هذا الأسبوع'),
        ('month', 'هذا الشهر'),
        ('year', 'هذه السنة'),
        ('all', 'الكل'),
    ], default='month', required=True, string='الفترة')

    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id,
        readonly=True,
    )

    date_label = fields.Char(compute='_compute_totals', string='نطاق الفترة')

    maintenance_total = fields.Monetary(compute='_compute_totals', currency_field='currency_id', string='صيانة')
    arrears_total = fields.Monetary(compute='_compute_totals', currency_field='currency_id', string='متأخرات')
    advance_total = fields.Monetary(compute='_compute_totals', currency_field='currency_id', string='مقدم')
    other_total = fields.Monetary(compute='_compute_totals', currency_field='currency_id', string='أخرى')
    grand_total = fields.Monetary(compute='_compute_totals', currency_field='currency_id', string='الإجمالي')

    maintenance_count = fields.Integer(compute='_compute_totals')
    arrears_count = fields.Integer(compute='_compute_totals')
    advance_count = fields.Integer(compute='_compute_totals')
    other_count = fields.Integer(compute='_compute_totals')

    @api.depends('period')
    def _compute_totals(self):
        today = fields.Date.today()

        for rec in self:
            if rec.period == 'week':
                date_from = today - relativedelta(days=today.weekday())
                date_to = today
                rec.date_label = f"{date_from}  ←  {date_to}"
            elif rec.period == 'month':
                date_from = today.replace(day=1)
                date_to = today
                rec.date_label = f"{date_from}  ←  {date_to}"
            elif rec.period == 'year':
                date_from = today.replace(month=1, day=1)
                date_to = today
                rec.date_label = f"سنة {today.year}"
            else:
                date_from = False
                date_to = False
                rec.date_label = "جميع الفترات"

            base_domain = [('state', '=', 'posted')]
            if date_from:
                base_domain += [('invoice_date', '>=', date_from)]
            if date_to:
                base_domain += [('invoice_date', '<=', date_to)]

            treasury_map = [
                ('صيانة', 'maintenance_total', 'maintenance_count'),
                ('متأخرات', 'arrears_total', 'arrears_count'),
                ('مقدم', 'advance_total', 'advance_count'),
                ('أخرى', 'other_total', 'other_count'),
            ]

            grand = 0.0
            for t_name, total_f, count_f in treasury_map:
                treasury = self.env['compound.treasury'].search(
                    [('name', '=', t_name)], limit=1
                )
                if treasury:
                    moves = self.env['account.move'].search(
                        base_domain + [('treasury_id', '=', treasury.id)]
                    )
                    total = sum(moves.mapped('amount_total'))
                    count = len(moves)
                else:
                    total = 0.0
                    count = 0
                setattr(rec, total_f, total)
                setattr(rec, count_f, count)
                grand += total

            rec.grand_total = grand

    # ─── Period switchers ────────────────────────────────────────────────────

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'لوحة الخزن',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'main',
        }

    def action_set_week(self):
        self.write({'period': 'week'})
        return self._reopen()

    def action_set_month(self):
        self.write({'period': 'month'})
        return self._reopen()

    def action_set_year(self):
        self.write({'period': 'year'})
        return self._reopen()

    def action_set_all(self):
        self.write({'period': 'all'})
        return self._reopen()

    # ─── Drill-down actions ──────────────────────────────────────────────────

    def _view_treasury_invoices(self, treasury_name):
        today = fields.Date.today()
        if self.period == 'week':
            date_from = today - relativedelta(days=today.weekday())
            date_to = today
        elif self.period == 'month':
            date_from = today.replace(day=1)
            date_to = today
        elif self.period == 'year':
            date_from = today.replace(month=1, day=1)
            date_to = today
        else:
            date_from = False
            date_to = False

        treasury = self.env['compound.treasury'].search(
            [('name', '=', treasury_name)], limit=1
        )
        domain = [('treasury_id', '=', treasury.id if treasury else False),
                  ('state', '=', 'posted')]
        if date_from:
            domain += [('invoice_date', '>=', date_from)]
        if date_to:
            domain += [('invoice_date', '<=', date_to)]

        return {
            'type': 'ir.actions.act_window',
            'name': f'فواتير — {treasury_name}',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': domain,
        }

    def action_view_maintenance(self):
        return self._view_treasury_invoices('صيانة')

    def action_view_arrears(self):
        return self._view_treasury_invoices('متأخرات')

    def action_view_advance(self):
        return self._view_treasury_invoices('مقدم')

    def action_view_other(self):
        return self._view_treasury_invoices('أخرى')

    def action_open_importer(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'استيراد فواتير الخزنة',
            'res_model': 'compound.treasury.importer',
            'view_mode': 'form',
            'target': 'new',
        }

    def action_export_excel(self):
        """تصدير بيانات الخزن للفترة الحالية إلى Excel"""
        import io, base64
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter
        except ImportError:
            raise ValidationError('مكتبة openpyxl غير مثبتة على الخادم.')

        today = fields.Date.today()

        if self.period == 'week':
            date_from = today - relativedelta(days=today.weekday())
            date_to = today
            period_label = f"الأسبوع  {date_from}  ←  {date_to}"
        elif self.period == 'month':
            date_from = today.replace(day=1)
            date_to = today
            period_label = f"شهر {today.month}/{today.year}"
        elif self.period == 'year':
            date_from = today.replace(month=1, day=1)
            date_to = today
            period_label = f"سنة {today.year}"
        else:
            date_from = False
            date_to = False
            period_label = "جميع الفترات"

        base_domain = [('state', '=', 'posted'), ('treasury_id', '!=', False)]
        if date_from:
            base_domain += [('invoice_date', '>=', date_from)]
        if date_to:
            base_domain += [('invoice_date', '<=', date_to)]

        moves = self.env['account.move'].search(
            base_domain, order='treasury_id, invoice_date'
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "لوحة الخزن"
        ws.sheet_view.rightToLeft = True

        # ─── الألوان والخطوط ──────────────────────────────────────────────
        DARK_BLUE  = "1A5276"
        LIGHT_BLUE = "D6EAF8"
        GREEN      = "1E8449"
        RED        = "C0392B"
        ORANGE     = "CA6F1E"
        PURPLE     = "6C3483"
        GREY       = "BFC9CA"

        def hdr(text, bg=DARK_BLUE, fg="FFFFFF", bold=True, sz=11):
            f = Font(bold=bold, color=fg, size=sz, name="Arial")
            return f, PatternFill("solid", fgColor=bg), text

        def style(cell, bg=None, fg="000000", bold=False, sz=10, align="right"):
            cell.font = Font(bold=bold, color=fg, size=sz, name="Arial")
            if bg:
                cell.fill = PatternFill("solid", fgColor=bg)
            cell.alignment = Alignment(horizontal=align, vertical="center",
                                        wrap_text=False)

        # ─── عنوان ───────────────────────────────────────────────────────
        ws.merge_cells("A1:J1")
        ws["A1"] = "كومباوند رياض العمار — لوحة الخزن"
        style(ws["A1"], bg=DARK_BLUE, fg="FFFFFF", bold=True, sz=14, align="center")
        ws.row_dimensions[1].height = 28

        ws.merge_cells("A2:J2")
        ws["A2"] = period_label
        style(ws["A2"], bg=LIGHT_BLUE, bold=False, sz=11, align="center")
        ws.row_dimensions[2].height = 20

        # ─── ملخص الخزن ─────────────────────────────────────────────────
        ws.append([])  # row 3 empty

        treasury_colors = {
            'صيانة':   GREEN,
            'متأخرات': RED,
            'مقدم':    DARK_BLUE,
            'أخرى':    ORANGE,
        }

        summary_headers = ["الخزنة", "عدد الفواتير", "الإجمالي"]
        for ci, h in enumerate(summary_headers, 1):
            c = ws.cell(row=4, column=ci, value=h)
            f, fill, _ = hdr(h)
            c.font = f; c.fill = fill
            c.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[4].height = 18

        treasuries = self.env['compound.treasury'].search([], order='sequence')
        grand_total = 0.0
        summary_row = 5
        for t in treasuries:
            t_moves = moves.filtered(lambda m: m.treasury_id.id == t.id)
            total = sum(t_moves.mapped('amount_total'))
            grand_total += total
            color = treasury_colors.get(t.name, PURPLE)
            row_data = [t.name, len(t_moves), total]
            for ci, val in enumerate(row_data, 1):
                c = ws.cell(row=summary_row, column=ci, value=val)
                style(c, bg=color, fg="FFFFFF", bold=(ci == 1), sz=11,
                      align="center")
            ws.row_dimensions[summary_row].height = 18
            summary_row += 1

        # صف الإجمالي الكلي
        ws.cell(row=summary_row, column=1, value="الإجمالي الكلي")
        ws.cell(row=summary_row, column=2, value=len(moves))
        ws.cell(row=summary_row, column=3, value=grand_total)
        for ci in range(1, 4):
            style(ws.cell(row=summary_row, column=ci),
                  bg="2C3E50", fg="FFFFFF", bold=True, sz=11, align="center")
        ws.row_dimensions[summary_row].height = 20

        # ─── جدول التفاصيل ────────────────────────────────────────────────
        detail_start = summary_row + 2
        ws.cell(row=detail_start - 1, column=1, value="تفاصيل الفواتير")
        style(ws.cell(row=detail_start - 1, column=1),
              bg=DARK_BLUE, fg="FFFFFF", bold=True, sz=12)

        col_headers = [
            "م", "التاريخ", "رقم الفاتورة", "الساكن",
            "الشقة", "العمارة", "الخزنة",
            "المبلغ", "طريقة الدفع", "رقم التحويل"
        ]
        for ci, h in enumerate(col_headers, 1):
            c = ws.cell(row=detail_start, column=ci, value=h)
            f, fill, _ = hdr(h, sz=10)
            c.font = f; c.fill = fill
            c.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[detail_start].height = 18

        pm_labels = {'cash': 'كاش', 'bank': 'بنك / تحويل'}

        for idx, move in enumerate(moves, 1):
            r = detail_start + idx
            row_vals = [
                idx,
                str(move.invoice_date) if move.invoice_date else '',
                move.name or '',
                move.partner_id.name if move.partner_id else '',
                move.unit_id.name if move.unit_id else '',
                (move.unit_id.building_id.name if move.unit_id
                 else (move.treasury_id.name if move.treasury_id else '')),
                move.treasury_id.name if move.treasury_id else '',
                move.amount_total,
                pm_labels.get(move.payment_method, '') if move.payment_method else '',
                move.transfer_number or '',
            ]
            bg = "F2F3F4" if idx % 2 == 0 else None
            for ci, val in enumerate(row_vals, 1):
                c = ws.cell(row=r, column=ci, value=val)
                style(c, bg=bg, sz=10,
                      align="center" if ci in (1, 8) else "right")
            ws.row_dimensions[r].height = 16

        # ─── ضبط عرض الأعمدة ──────────────────────────────────────────────
        col_widths = [5, 13, 18, 25, 10, 12, 12, 14, 14, 16]
        for ci, w in enumerate(col_widths, 1):
            ws.column_dimensions[get_column_letter(ci)].width = w

        # ─── تصدير ───────────────────────────────────────────────────────
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        file_data = base64.b64encode(buf.read())

        filename = f"treasury_{today}.xlsx"
        attachment = self.env['ir.attachment'].create({
            'name': filename,
            'type': 'binary',
            'datas': file_data,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'res_model': self._name,
            'res_id': self.id,
        })

        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{attachment.id}?download=true',
            'target': 'new',
        }
