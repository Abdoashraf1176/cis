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

            # استخراج أسماء الأشهر والسنوات
            years_row = df.iloc[2]  # الصف الثالث (index 2)
            months_row = df.iloc[3]  # الصف الرابع (index 3)

            # بناء قائمة بالأشهر والسنوات
            month_year_mapping = []
            current_year = None

            for col_idx in range(2, len(df.columns)):
                year_val = years_row.iloc[col_idx]
                month_val = months_row.iloc[col_idx]

                if pd.notna(year_val) and str(year_val).isdigit():
                    current_year = int(year_val)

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

            # استخراج بيانات الوحدات (من الصف 4 وما بعده)
            units_data = []

            for row_idx in range(4, len(df)):
                row = df.iloc[row_idx]
                unit_number = row.iloc[0]
                partner_name = row.iloc[1]

                if pd.notna(unit_number):
                    unit_number = str(unit_number).strip()
                    partner_name = str(partner_name).strip() if pd.notna(partner_name) else ''

                    collections = []
                    for mapping in month_year_mapping:
                        col_idx = mapping['col_idx']
                        amount = row.iloc[col_idx]

                        if pd.notna(amount):
                            try:
                                amount = float(amount)
                            except:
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
                    if unit_data.get('unit_number'):
                        unit_number = str(unit_data['unit_number'])
                        first_part = unit_number[0]
                        if len(unit_number) == 4:
                            first_part = unit_number[:2]
                        floor_id = self.env['compound.floor'].search([
                            ('name', '=', first_part)
                        ], limit=1)
                        self.floor_id = floor_id.id
                    partner = self.env['res.partner'].search([
                        ('name', '=', unit_data['partner_name'])
                    ], limit=1)

                    if not partner and unit_data['partner_name']:
                        partner = self.env['res.partner'].create({
                            'name': unit_data['partner_name'],
                            'building_id': self.building_id.id,
                            'floor_id': self.floor_id.id,
                        })
                        partners_created += 1
                        log_messages.append(f"تم إنشاء شريك جديد: {unit_data['partner_name']}")

                    # البحث عن الوحدة أو إنشاء جديدة
                    unit = self.env['compound.unit'].search([
                        ('name', '=', unit_data['unit_number']),
                        ('floor_id', '=', self.floor_id.id)
                    ], limit=1)

                    if not unit:
                        unit = self.env['compound.unit'].create({
                            'name': unit_data['unit_number'],
                            'floor_id': self.floor_id.id,
                            'partner_id': partner.id if partner else False,
                            'status': 'occupied' if partner else 'available'
                        })
                        units_created += 1
                        log_messages.append(f"تم إنشاء وحدة جديدة: {unit_data['unit_number']}")
                    else:
                        # تحديث الشريك إذا كانت الوحدة موجودة
                        if partner:
                            unit.write({'partner_id': partner.id})

                    # إنشاء سجلات التحصيل
                    for collection_data in unit_data['collections']:
                        # البحث عن سجل موجود
                        existing_collection = self.env['unit.collection'].search([
                            ('unit_id', '=', unit.id),
                            ('year', '=', collection_data['year']),
                            ('month', '=', collection_data['month'])
                        ], limit=1)

                        if existing_collection:
                            # تحديث المبلغ
                            existing_collection.write({
                                'amount_paid': collection_data['amount_paid']
                            })
                        else:
                            # إنشاء سجل جديد
                            self.env['unit.collection'].create({
                                'unit_id': unit.id,
                                'year': collection_data['year'],
                                'month': collection_data['month'],
                                'amount_paid': collection_data['amount_paid'],
                                'is_paid': True if collection_data['amount_paid'] > 0.0 else False
                            })
                            collections_created += 1

                except Exception as e:
                    log_messages.append(f"خطأ في معالجة الوحدة {unit_data['unit_number']}: {str(e)}")
                    _logger.error(f"Error processing unit {unit_data['unit_number']}: {str(e)}")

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
