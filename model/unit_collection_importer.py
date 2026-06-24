# -*- coding: utf-8 -*-
"""
سكريبت لاستيراد بيانات التحصيلات من ملف Excel إلى Odoo 17

الاستخدام:
1. رفع الملف إلى السيرفر
2. تشغيل السكريبت من واجهة Odoo أو من خلال XML-RPC
"""

import pandas as pd
import logging
from odoo import models, fields, api
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class UnitCollectionImporter(models.TransientModel):
    _name = 'unit.collection.importer'
    _description = 'استيراد التحصيلات من Excel'

    file_data = fields.Binary(string='ملف Excel', required=True)
    file_name = fields.Char(string='اسم الملف')

    building_id = fields.Many2one(
        'compound.building',
        string='العمارة',
        required=True,
        help='اختر العمارة التي تنتمي إليها الوحدات'
    )

    floor_id = fields.Many2one(
        'compound.floor',
        string='الدور',
        domain="[('building_id', '=', building_id)]",
        help='اختر الدور'
    )

    import_log = fields.Text(string='سجل الاستيراد', readonly=True)

    def _parse_excel_file(self, file_path):
        """
        قراءة وتحليل ملف Excel
        """
        try:
            # قراءة الملف بدون ترويسة
            df = pd.read_excel(file_path, header=None)

            # تحديد صف البيانات (الصف 4 يحتوي على أرقام الوحدات)
            # الصف 2 يحتوي على السنوات
            # الصف 3 يحتوي على أسماء الأشهر

            # ── اكتشاف تلقائي لصفوف السنة والشهر ─────────────────────────────
            # بدلاً من hardcoded indices، نبحث في أول 15 صف

            year_row_idx = None
            month_row_idx = None

            for ri in range(min(15, len(df))):
                row = df.iloc[ri]
                for ci in range(len(df.columns)):
                    val = row.iloc[ci]
                    if pd.notna(val):
                        try:
                            y = int(float(str(val).strip()))
                            if 2000 <= y <= 2100:
                                year_row_idx = ri
                                break
                        except (ValueError, TypeError):
                            pass
                if year_row_idx is not None:
                    break

            # صف الشهور يكون مباشرة بعد صف السنة
            if year_row_idx is not None:
                for ri in range(year_row_idx + 1, min(year_row_idx + 5, len(df))):
                    row = df.iloc[ri]
                    for ci in range(len(df.columns)):
                        val = row.iloc[ci]
                        if pd.notna(val) and self._get_month_number(str(val).strip()):
                            month_row_idx = ri
                            break
                    if month_row_idx is not None:
                        break

            # fallback لو الاكتشاف فشل
            if year_row_idx is None:
                year_row_idx = 2
            if month_row_idx is None:
                month_row_idx = year_row_idx + 1

            data_start_row = month_row_idx + 1

            years_row = df.iloc[year_row_idx]
            months_row = df.iloc[month_row_idx]

            # بناء قائمة بالأشهر والسنوات
            month_year_mapping = []
            current_year = None

            for col_idx in range(len(df.columns)):
                year_val = years_row.iloc[col_idx]
                month_val = months_row.iloc[col_idx]

                if pd.notna(year_val):
                    try:
                        year_int = int(float(str(year_val).strip()))
                        if 2000 <= year_int <= 2100:
                            current_year = year_int
                    except (ValueError, TypeError):
                        pass

                if pd.notna(month_val) and current_year:
                    month_name = str(month_val).strip()
                    month_num = self._get_month_number(month_name)
                    if month_num:
                        month_year_mapping.append({
                            'col_idx': col_idx,
                            'year': current_year,
                            'month': month_num,
                            'month_name': month_name
                        })

            # ── تحديد عمودَي رقم الشقة والاسم تلقائياً ──────────────────────────
            # نبحث في أول 10 صفوف بيانات عن أول عمود يحتوي على أرقام 3-4 خانات
            # (مثل 402، 601، 1107) لأن العمارات تُرقَّم هكذا.
            # أي عمود قبله يُعتبر "م" ونتخطاه.
            unit_col_idx = 0
            name_col_idx = 1
            for sample_row_idx in range(data_start_row, min(data_start_row + 10, len(df))):
                sample_row = df.iloc[sample_row_idx]
                for ci in range(min(4, len(df.columns))):
                    val = sample_row.iloc[ci]
                    if pd.notna(val):
                        val_str = str(val).strip()
                        try:
                            val_int = int(float(val_str))
                            if 100 <= val_int <= 9999:  # يبدو رقم شقة
                                unit_col_idx = ci
                                name_col_idx = ci + 1
                                break
                        except (ValueError, TypeError):
                            pass
                else:
                    continue
                break

            # استخراج بيانات الوحدات
            units_data = []

            for row_idx in range(data_start_row, len(df)):
                row = df.iloc[row_idx]
                unit_number = row.iloc[unit_col_idx] if unit_col_idx < len(row) else None
                partner_name = row.iloc[name_col_idx] if name_col_idx < len(row) else None

                if pd.notna(unit_number):
                    unit_number = str(unit_number).strip()

                    # تخطي صفوف المجاميع أو الصفوف غير الرقمية ("الإجمالى" وغيره)
                    if not any(c.isdigit() for c in unit_number):
                        continue

                    # معالجة الوحدات المدمجة مثل "1003،1004" أو "803/804"
                    for sep in ('،', ',', '/', '\\'):
                        if sep in unit_number:
                            unit_number = unit_number.split(sep)[0].strip()
                            break

                    # تنظيف رقم الشقة إذا كان float مثل "402.0"
                    try:
                        unit_number = str(int(float(unit_number)))
                    except (ValueError, TypeError):
                        pass

                    partner_name_str = str(partner_name).strip() if pd.notna(partner_name) else ''

                    # تجاهل partner_name لو كان رقماً (ليس اسماً)
                    if partner_name_str and partner_name_str.replace('.', '').replace('/', '').isdigit():
                        partner_name_str = ''

                    partner_name = partner_name_str

                    collections = []
                    for mapping in month_year_mapping:
                        col_idx = mapping['col_idx']
                        amount = row.iloc[col_idx]

                        if pd.notna(amount):
                            try:
                                amount = float(amount)
                            except (ValueError, TypeError):
                                amount = 0.0
                        else:
                            amount = 0.0

                        collections.append({
                            'year': mapping['year'],
                            'month': str(mapping['month']),
                            'amount_paid': amount
                        })

                    units_data.append({
                        'unit_number': unit_number,
                        'partner_name': partner_name,
                        'collections': collections
                    })

            return units_data

        except Exception as e:
            raise ValidationError(f'خطأ في قراءة ملف Excel: {str(e)}')

    def _get_month_number(self, month_name):
        """
        تحويل اسم الشهر بالعربي إلى رقم
        """
        month_map = {
            'يناير': '1',
            'فبراير': '2',
            'مارس': '3',
            'أبريل': '4',
            'مايو': '5',
            'يونيو': '6',
            'يونيه': '6',
            'يوليو': '7',
            'أغسطس': '8',
            'سبتمبر': '9',
            'أكتوبر': '10',
            'نوفمبر': '11',
            'ديسمبر': '12'
        }
        return month_map.get(month_name.strip())

    def action_import(self):
        """
        تنفيذ عملية الاستيراد
        """
        self.ensure_one()

        if not self.file_data:
            raise ValidationError('يرجى رفع ملف Excel أولاً')

        # حفظ الملف مؤقتاً
        import tempfile
        import base64

        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp_file:
            tmp_file.write(base64.b64decode(self.file_data))
            tmp_file_path = tmp_file.name

        try:
            # قراءة البيانات
            units_data = self._parse_excel_file(tmp_file_path)

            log_messages = []
            units_created = 0
            partners_created = 0
            collections_created = 0

            for unit_data in units_data:
                try:
                    with self.env.cr.savepoint():
                        # ─ تحديد الدور من رقم الشقة ─
                        floor = self.floor_id  # default من اختيار المستخدم
                        if unit_data.get('unit_number'):
                            unit_number = str(unit_data['unit_number'])
                            # استخراج رقم الدور: أول رقم/رقمان من رقم الشقة
                            if len(unit_number) >= 4:
                                first_part = unit_number[:2]
                            else:
                                first_part = unit_number[0]

                            try:
                                floor_num = int(first_part)
                            except ValueError:
                                floor_num = None

                            # البحث بالاسم أو الرقم
                            domain = [('building_id', '=', self.building_id.id)]
                            if floor_num is not None:
                                domain += ['|',
                                           ('name', '=', first_part),
                                           ('number', '=', floor_num)]
                            else:
                                domain += [('name', '=', first_part)]

                            detected = self.env['compound.floor'].search(domain, limit=1)

                            if detected:
                                floor = detected
                            elif floor_num is not None:
                                # إنشاء الدور تلقائياً إذا لم يكن موجوداً
                                floor = self.env['compound.floor'].create({
                                    'name': first_part,
                                    'number': floor_num,
                                    'building_id': self.building_id.id,
                                })
                                log_messages.append(f"✦ تم إنشاء الدور '{first_part}' تلقائياً")

                        # ─ الشريك ─
                        partner = self.env['res.partner'].search([
                            ('name', '=', unit_data['partner_name'])
                        ], limit=1)

                        if not partner and unit_data['partner_name']:
                            partner = self.env['res.partner'].create({
                                'name': unit_data['partner_name'],
                                'building_id': self.building_id.id,
                                'floor_id': floor.id if floor else False,
                                'customer_rank': 1,
                            })
                            partners_created += 1
                            log_messages.append(f"✓ شريك جديد: {unit_data['partner_name']}")

                        # ─ الوحدة ─
                        unit = self.env['compound.unit'].search([
                            ('name', '=', unit_data['unit_number']),
                            ('building_id', '=', self.building_id.id),
                        ], limit=1)

                        if not unit:
                            if not floor:
                                log_messages.append(
                                    f"⚠ لا يمكن تحديد الدور للوحدة {unit_data['unit_number']} — تم تخطيها"
                                )
                                continue
                            unit = self.env['compound.unit'].create({
                                'name': unit_data['unit_number'],
                                'floor_id': floor.id,
                                'partner_id': partner.id if partner else False,
                                'status': 'occupied' if partner else 'available',
                            })
                            units_created += 1
                            log_messages.append(f"✓ تم إنشاء وحدة: {unit_data['unit_number']}")
                        else:
                            if partner:
                                unit.write({'partner_id': partner.id})

                        if not unit:
                            continue

                        # ─ سجلات التحصيل ─
                        for collection_data in unit_data['collections']:
                            existing = self.env['unit.collection'].search([
                                ('unit_id', '=', unit.id),
                                ('year', '=', collection_data['year']),
                                ('month', '=', collection_data['month']),
                            ], limit=1)

                            if existing:
                                existing.write({'amount_paid': collection_data['amount_paid']})
                            else:
                                self.env['unit.collection'].create({
                                    'unit_id': unit.id,
                                    'year': collection_data['year'],
                                    'month': collection_data['month'],
                                    'amount_paid': collection_data['amount_paid'],
                                    'is_paid': collection_data['amount_paid'] > 0.0,
                                })
                                collections_created += 1

                except Exception as e:
                    log_messages.append(
                        f"✗ خطأ في الوحدة {unit_data.get('unit_number', '؟')}: {str(e)}"
                    )
                    _logger.error("Import error for unit %s: %s",
                                  unit_data.get('unit_number'), str(e))

            # تحديث سجل الاستيراد
            summary = f"""
تم الاستيراد بنجاح!

إحصائيات:
- عدد الوحدات المُنشأة: {units_created}
- عدد الشركاء المُنشأين: {partners_created}
- عدد سجلات التحصيل المُنشأة: {collections_created}

التفاصيل:
{chr(10).join(log_messages)}
            """

            self.write({'import_log': summary})

            return {
                'type': 'ir.actions.act_window',
                'res_model': self._name,
                'res_id': self.id,
                'view_mode': 'form',
                'target': 'new',
            }

        except Exception as e:
            raise ValidationError(f'خطأ في عملية الاستيراد: {str(e)}')

        finally:
            # حذف الملف المؤقت
            import os
            try:
                os.unlink(tmp_file_path)
            except:
                pass
