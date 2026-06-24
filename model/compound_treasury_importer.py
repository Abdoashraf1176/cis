# -*- coding: utf-8 -*-
import pandas as pd
import logging
import tempfile
import base64
import os
from odoo import models, fields, api
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class CompoundTreasuryImporter(models.TransientModel):
    _name = 'compound.treasury.importer'
    _description = 'استيراد فواتير الخزنة من Excel'

    file_data = fields.Binary(string='ملف Excel', required=True)
    file_name = fields.Char(string='اسم الملف')
    import_log = fields.Text(string='نتيجة الاستيراد', readonly=True)

    # ── خريطة أسماء أعمدة Excel → مفتاح داخلي ─────────────────────────────
    _COL_MAP = {
        'الاسم':        'partner',
        'العميل':       'partner',
        'الساكن':       'partner',
        'الخزنة':       'treasury',
        'المبلغ':       'amount',
        'الوحدة':       'unit',
        'العمارة':      'building',
        'التاريخ':      'date',
        'البيان':       'description',
        'طريقة الدفع': 'payment_method',
        'رقم التحويل': 'transfer_number',
        'ملاحظات':     'notes',
        'ملاحظـات':    'notes',
    }

    def _detect_columns(self, df):
        """يبحث في أول 10 صفوف عن صف العناوين ويعيد (header_idx, col_positions)"""
        for ri in range(min(10, len(df))):
            row_vals = [str(v).strip() if pd.notna(v) else '' for v in df.iloc[ri]]
            found = {self._COL_MAP[h]: ci
                     for ci, h in enumerate(row_vals)
                     if h in self._COL_MAP}
            # يحتاج على الأقل: الاسم + الخزنة + المبلغ
            if 'partner' in found and 'treasury' in found and 'amount' in found:
                return ri, found
        return None, {}

    def _cell(self, row, pos, key):
        ci = pos.get(key)
        if ci is None or ci >= len(row):
            return None
        val = row.iloc[ci]
        return None if (pd.isna(val) if not isinstance(val, str) else False) else val

    def action_import(self):
        self.ensure_one()
        if not self.file_data:
            raise ValidationError('يرجى رفع ملف Excel أولاً')

        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp:
            tmp.write(base64.b64decode(self.file_data))
            tmp_path = tmp.name

        try:
            df = pd.read_excel(tmp_path, header=None)
        except Exception as e:
            raise ValidationError(f'خطأ في قراءة الملف: {e}')
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

        header_idx, col_pos = self._detect_columns(df)
        if header_idx is None:
            raise ValidationError(
                'لم يتم إيجاد عناوين الأعمدة.\n'
                'يجب أن يحتوي الملف على أعمدة: الاسم، الخزنة، المبلغ'
            )

        log = []
        created = skipped = errors = 0

        # نحتاج product افتراضي للفاتورة
        product = self.env['product.product'].search(
            [('name', '=', 'خدمات الكومباوند')], limit=1
        )
        if not product:
            product = self.env['product.product'].create({
                'name': 'خدمات الكومباوند',
                'type': 'service',
                'invoice_policy': 'order',
            })

        today = fields.Date.today()

        for ri in range(header_idx + 1, len(df)):
            row = df.iloc[ri]

            partner_name = self._cell(row, col_pos, 'partner')
            treasury_name = self._cell(row, col_pos, 'treasury')
            amount_raw = self._cell(row, col_pos, 'amount')

            # تخطي الصفوف الفارغة
            if not partner_name or not treasury_name or amount_raw is None:
                continue

            try:
                amount = float(str(amount_raw).strip().replace(',', ''))
            except (ValueError, TypeError):
                log.append(f"✗ مبلغ غير صحيح في الصف {ri + 1}: {amount_raw}")
                errors += 1
                continue

            if amount <= 0:
                skipped += 1
                continue

            try:
                with self.env.cr.savepoint():
                    # ─ الخزنة ─
                    treasury = self.env['compound.treasury'].search(
                        [('name', '=', str(treasury_name).strip())], limit=1
                    )
                    if not treasury:
                        log.append(f"⚠ خزنة غير موجودة '{treasury_name}' — صف {ri + 1}")
                        errors += 1
                        continue

                    # ─ الشريك ─
                    partner = self.env['res.partner'].search(
                        [('name', '=', str(partner_name).strip())], limit=1
                    )
                    if not partner:
                        partner = self.env['res.partner'].create({
                            'name': str(partner_name).strip(),
                            'customer_rank': 1,
                        })

                    # ─ الوحدة (اختياري) ─
                    unit = self.env['compound.unit'].browse()
                    unit_ref = self._cell(row, col_pos, 'unit')
                    building_ref = self._cell(row, col_pos, 'building')
                    if unit_ref:
                        dom = [('name', '=', str(unit_ref).strip())]
                        if building_ref:
                            building = self.env['compound.building'].search([
                                '|',
                                ('name', '=', str(building_ref).strip()),
                                ('code', '=', str(building_ref).strip()),
                            ], limit=1)
                            if building:
                                dom += [('building_id', '=', building.id)]
                        unit = self.env['compound.unit'].search(dom, limit=1)

                    # ─ التاريخ ─
                    date_raw = self._cell(row, col_pos, 'date')
                    inv_date = today
                    if date_raw:
                        try:
                            inv_date = pd.to_datetime(str(date_raw)).date()
                        except Exception:
                            inv_date = today

                    # ─ البيان ─
                    description = self._cell(row, col_pos, 'description')
                    line_name = str(description).strip() if description else \
                        f"{treasury.name} — {partner.name}"

                    # ─ طريقة الدفع ─
                    pay_method = self._cell(row, col_pos, 'payment_method')
                    transfer_no = self._cell(row, col_pos, 'transfer_number')

                    pm_val = False
                    if pay_method:
                        pay_str = str(pay_method).strip()
                        if 'بنك' in pay_str or 'تحويل' in pay_str:
                            pm_val = 'bank'
                        elif 'كاش' in pay_str or 'نقد' in pay_str:
                            pm_val = 'cash'

                    # ─ إنشاء الفاتورة ─
                    invoice_vals = {
                        'move_type': 'out_invoice',
                        'partner_id': partner.id,
                        'invoice_date': inv_date,
                        'treasury_id': treasury.id,
                        'unit_id': unit.id if unit else False,
                        'payment_method': pm_val,
                        'transfer_number': str(transfer_no).strip() if transfer_no else False,
                        'invoice_line_ids': [(0, 0, {
                            'product_id': product.id,
                            'name': line_name,
                            'quantity': 1,
                            'price_unit': amount,
                        })],
                    }
                    self.env['account.move'].create(invoice_vals)
                    created += 1
                    log.append(
                        f"✓ {partner.name} — {treasury.name} — {amount:,.2f}"
                        + (f" / شقة {unit.name}" if unit else "")
                    )

            except Exception as e:
                log.append(f"✗ خطأ في الصف {ri + 1}: {e}")
                errors += 1
                _logger.error("Treasury import row %d: %s", ri + 1, e)

        summary = f"""تم الاستيراد!

إحصائيات:
- فواتير أُنشئت (مسودة): {created}
- صفوف تم تخطيها (مبلغ = 0): {skipped}
- أخطاء: {errors}

التفاصيل:
{chr(10).join(log)}"""

        self.write({'import_log': summary})
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
