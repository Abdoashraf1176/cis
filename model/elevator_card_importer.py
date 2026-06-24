# -*- coding: utf-8 -*-
import pandas as pd
import logging
import tempfile
import base64
import os
from odoo import models, fields
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class ElevatorCardImporter(models.TransientModel):
    _name = 'elevator.card.importer'
    _description = 'استيراد كارتات الاسانسير من Excel'

    file_data = fields.Binary(string='ملف Excel', required=True)
    file_name = fields.Char(string='اسم الملف')
    import_log = fields.Text(string='سجل الاستيراد', readonly=True)

    # خريطة أسماء الأعمدة المتوقعة → مفتاح داخلي
    _HEADER_MAP = {
        'رقم الكارتة': 'code',
        'الشقة':        'unit',
        'العمارة':      'building',
        'الاسم':        'name',
        'ملاحظـات':    'notes',
        'ملاحظات':     'notes',
    }

    def _parse_excel_file(self, file_path):
        """
        يقرأ الملف بدون header ثم يبحث ديناميكياً عن صف العناوين العربية
        (يدعم وجود صفوف إضافية قبل العناوين مثل "Column1, Column2...").
        """
        try:
            df = pd.read_excel(file_path, header=None)
        except Exception as e:
            raise ValidationError(f'خطأ في قراءة ملف Excel: {str(e)}')

        # ── اكتشاف صف العناوين ─────────────────────────────────────────────
        header_row_idx = None
        col_pos = {}          # مفتاح داخلي → رقم العمود

        for ri in range(min(10, len(df))):
            row_vals = [str(v).strip() if pd.notna(v) else '' for v in df.iloc[ri]]
            found = {self._HEADER_MAP[h]: ci
                     for ci, h in enumerate(row_vals)
                     if h in self._HEADER_MAP}
            if 'code' in found and ('unit' in found or 'building' in found):
                header_row_idx = ri
                col_pos = found
                break

        if header_row_idx is None or 'code' not in col_pos:
            raise ValidationError(
                'لم يتم إيجاد عمود "رقم الكارتة" في الملف.\n'
                'تأكد أن الصف الأول من البيانات يحتوي على: رقم الكارتة | الشقة | العمارة | الاسم'
            )

        # ── استخراج البيانات ────────────────────────────────────────────────
        cards_data = []

        def _cell(row, key):
            ci = col_pos.get(key)
            if ci is None or ci >= len(row):
                return None
            val = row.iloc[ci]
            return None if pd.isna(val) else val

        for ri in range(header_row_idx + 1, len(df)):
            row = df.iloc[ri]

            card_code   = _cell(row, 'code')
            unit_number = _cell(row, 'unit')
            building_ref = _cell(row, 'building')
            partner_name = _cell(row, 'name')
            notes        = _cell(row, 'notes')

            # الشرط الوحيد: لازم يكون في رقم كارتة
            if card_code is None or str(card_code).strip() == '':
                continue

            try:
                unit_clean = str(int(float(str(unit_number).strip())))
            except (ValueError, TypeError):
                unit_clean = str(unit_number).strip()

            try:
                building_clean = str(int(float(str(building_ref).strip())))
            except (ValueError, TypeError):
                building_clean = str(building_ref).strip()

            cards_data.append({
                'code':         str(card_code).strip(),
                'unit_number':  unit_clean,
                'building_ref': building_clean,
                'partner_name': str(partner_name).strip() if partner_name is not None else '',
                'notes':        str(notes).strip() if notes is not None else '',
            })

        return cards_data

    def action_import(self):
        self.ensure_one()

        if not self.file_data:
            raise ValidationError('يرجى رفع ملف Excel أولاً')

        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp:
            tmp.write(base64.b64decode(self.file_data))
            tmp_path = tmp.name

        try:
            cards_data = self._parse_excel_file(tmp_path)

            log_messages = []
            cards_created = 0
            cards_skipped = 0
            errors = 0

            for card in cards_data:
                try:
                    with self.env.cr.savepoint():
                        code = card['code']

                        # 1. التحقق من عدم تكرار الكارتة
                        existing = self.env['elevator.code'].search(
                            [('code', '=', code)], limit=1
                        )
                        if existing:
                            log_messages.append(f"ℹ الكارتة {code} موجودة مسبقاً — تم تخطيها")
                            cards_skipped += 1
                            continue

                        # 2. إيجاد العمارة (اختياري)
                        building = self.env['compound.building'].browse()
                        if card.get('building_ref'):
                            building = self.env['compound.building'].search([
                                '|',
                                ('name', '=', card['building_ref']),
                                ('code', '=', card['building_ref']),
                            ], limit=1)

                        # 3. إيجاد الشقة (اختياري)
                        unit = self.env['compound.unit'].browse()
                        if card.get('unit_number') and building:
                            unit = self.env['compound.unit'].search([
                                ('name', '=', card['unit_number']),
                                ('building_id', '=', building.id),
                            ], limit=1)
                        elif card.get('unit_number'):
                            unit = self.env['compound.unit'].search([
                                ('name', '=', card['unit_number']),
                            ], limit=1)

                        # 4. إيجاد الشريك (اختياري)
                        partner = unit.partner_id if unit else self.env['res.partner'].browse()
                        if not partner and card.get('partner_name'):
                            partner = self.env['res.partner'].search([
                                ('name', 'ilike', card['partner_name']),
                            ], limit=1)

                        # 5. إنشاء الكارتة بكل ما هو متاح
                        vals = {
                            'code':        code,
                            'unit_id':     unit.id if unit else False,
                            'building_id': building.id if building else (unit.building_id.id if unit else False),
                            'floor_id':    unit.floor_id.id if unit and unit.floor_id else False,
                            'partner_id':  partner.id if partner else False,
                            'active':      True,
                        }
                        self.env['elevator.code'].create(vals)
                        cards_created += 1

                        detail = code
                        if unit:
                            detail += f" — شقة {card['unit_number']}"
                        if building:
                            detail += f" / عمارة {card['building_ref']}"
                        if partner:
                            detail += f" / {partner.name}"
                        log_messages.append(f"✓ {detail}")

                except Exception as e:
                    log_messages.append(f"✗ خطأ في الكارتة {card.get('code', '؟')}: {str(e)}")
                    errors += 1
                    _logger.error("Error importing elevator card %s: %s", card.get('code'), e)

            summary = f"""تم الاستيراد!

إحصائيات:
- كارتات تم إنشاؤها: {cards_created}
- كارتات موجودة مسبقاً (تم تخطيها): {cards_skipped}
- أخطاء: {errors}
- إجمالي الصفوف: {len(cards_data)}

التفاصيل:
{chr(10).join(log_messages)}"""

            self.write({'import_log': summary})

            return {
                'type': 'ir.actions.act_window',
                'res_model': self._name,
                'res_id': self.id,
                'view_mode': 'form',
                'target': 'new',
            }

        except ValidationError:
            raise
        except Exception as e:
            raise ValidationError(f'خطأ في عملية الاستيراد: {str(e)}')
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
