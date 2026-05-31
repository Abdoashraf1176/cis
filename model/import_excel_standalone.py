#!/usr/bin/env python3
# -*- coding: utf-8 -*-


import xmlrpc.client
import pandas as pd
import base64
import sys
from datetime import datetime


class OdooImporter:
    def __init__(self, url, db, username, password):
        """
        تهيئة الاتصال بـ Odoo

        Args:
            url: عنوان سيرفر Odoo (مثل: http://localhost:8069)
            db: اسم قاعدة البيانات
            username: اسم المستخدم
            password: كلمة المرور
        """
        self.url = url
        self.db = db
        self.username = username
        self.password = password

        # الاتصال
        self.common = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/common')
        self.uid = self.common.authenticate(db, username, password, {})
        self.models = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/object')

        if not self.uid:
            raise Exception("فشل في الاتصال - تحقق من بيانات الاتصال")

        print(f"✓ تم الاتصال بنجاح بقاعدة البيانات: {db}")

    def execute(self, model, method, *args, **kwargs):
        """تنفيذ أمر على Odoo"""
        return self.models.execute_kw(
            self.db, self.uid, self.password,
            model, method, args, kwargs
        )

    def parse_excel(self, file_path):
        """
        قراءة وتحليل ملف Excel

        Returns:
            list: قائمة بيانات الوحدات والتحصيلات
        """
        print(f"\n📄 قراءة ملف Excel: {file_path}")

        # قراءة الملف
        df = pd.read_excel(file_path, header=None)

        # استخراج السنوات والأشهر
        years_row = df.iloc[2]
        months_row = df.iloc[3]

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

        print(f"✓ تم العثور على {len(month_year_mapping)} شهر/سنة")

        # استخراج بيانات الوحدات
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

        print(f"✓ تم العثور على {len(units_data)} وحدة")
        return units_data

    def _get_month_number(self, month_name):
        """تحويل اسم الشهر بالعربي إلى رقم"""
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

    def import_data(self, units_data, building_id, floor_id):
        """
        استيراد البيانات إلى Odoo

        Args:
            units_data: بيانات الوحدات من Excel
            building_id: معرّف العمارة
            floor_id: معرّف الدور
        """
        print(f"\n🚀 بدء عملية الاستيراد...")
        print(f"   العمارة: {building_id}")
        print(f"   الدور: {floor_id}")

        stats = {
            'units_created': 0,
            'units_updated': 0,
            'partners_created': 0,
            'collections_created': 0,
            'collections_updated': 0,
            'errors': []
        }

        for idx, unit_data in enumerate(units_data, 1):
            print(f"\n[{idx}/{len(units_data)}] معالجة الوحدة: {unit_data['unit_number']}")

            try:
                # البحث عن الشريك أو إنشاء جديد
                partner_id = None
                if unit_data['partner_name']:
                    partner_ids = self.execute(
                        'res.partner', 'search',
                        [('name', '=', unit_data['partner_name'])],
                        {'limit': 1}
                    )

                    if partner_ids:
                        partner_id = partner_ids[0]
                        print(f"  ✓ وجد الشريك: {unit_data['partner_name']}")
                    else:
                        partner_id = self.execute(
                            'res.partner', 'create',
                            {
                                'name': unit_data['partner_name'],
                                'building_id': building_id,
                                'floor_id': floor_id,
                            }
                        )
                        stats['partners_created'] += 1
                        print(f"  ✓ تم إنشاء شريك جديد: {unit_data['partner_name']}")

                # البحث عن الوحدة أو إنشاء جديدة
                unit_ids = self.execute(
                    'compound.unit', 'search',
                    [('name', '=', unit_data['unit_number']),
                     ('floor_id', '=', floor_id)],
                    {'limit': 1}
                )

                if unit_ids:
                    unit_id = unit_ids[0]
                    # تحديث الشريك
                    if partner_id:
                        self.execute(
                            'compound.unit', 'write',
                            [unit_id],
                            {'partner_id': partner_id}
                        )
                    stats['units_updated'] += 1
                    print(f"  ✓ تم تحديث الوحدة: {unit_data['unit_number']}")
                else:
                    unit_id = self.execute(
                        'compound.unit', 'create',
                        {
                            'name': unit_data['unit_number'],
                            'floor_id': floor_id,
                            'partner_id': partner_id if partner_id else False,
                            'status': 'occupied' if partner_id else 'available'
                        }
                    )
                    stats['units_created'] += 1
                    print(f"  ✓ تم إنشاء وحدة جديدة: {unit_data['unit_number']}")

                # إنشاء سجلات التحصيل
                for collection_data in unit_data['collections']:
                    # البحث عن سجل موجود
                    collection_ids = self.execute(
                        'unit.collection', 'search',
                        [('unit_id', '=', unit_id),
                         ('year', '=', collection_data['year']),
                         ('month', '=', collection_data['month'])],
                        {'limit': 1}
                    )

                    if collection_ids:
                        # تحديث المبلغ
                        self.execute(
                            'unit.collection', 'write',
                            collection_ids,
                            {'amount_paid': collection_data['amount_paid']}
                        )
                        stats['collections_updated'] += 1
                    else:
                        # إنشاء سجل جديد
                        self.execute(
                            'unit.collection', 'create',
                            {
                                'unit_id': unit_id,
                                'year': collection_data['year'],
                                'month': collection_data['month'],
                                'amount_paid': collection_data['amount_paid']
                            }
                        )
                        stats['collections_created'] += 1

            except Exception as e:
                error_msg = f"خطأ في معالجة الوحدة {unit_data['unit_number']}: {str(e)}"
                stats['errors'].append(error_msg)
                print(f"  ✗ {error_msg}")

        # عرض الإحصائيات
        print("\n" + "=" * 60)
        print("📊 ملخص عملية الاستيراد:")
        print("=" * 60)
        print(f"✓ وحدات تم إنشاؤها:        {stats['units_created']}")
        print(f"✓ وحدات تم تحديثها:        {stats['units_updated']}")
        print(f"✓ شركاء تم إنشاؤهم:         {stats['partners_created']}")
        print(f"✓ تحصيلات تم إنشاؤها:      {stats['collections_created']}")
        print(f"✓ تحصيلات تم تحديثها:      {stats['collections_updated']}")

        if stats['errors']:
            print(f"\n⚠ الأخطاء ({len(stats['errors'])}):")
            for error in stats['errors']:
                print(f"  - {error}")
        else:
            print("\n✓ اكتملت العملية بنجاح بدون أخطاء!")

        return stats


def main():
    """الدالة الرئيسية"""

    # إعدادات الاتصال بـ Odoo
    ODOO_URL = "http://localhost:8069"
    ODOO_DB = "odoo_db"
    ODOO_USERNAME = "admin"
    ODOO_PASSWORD = "admin"

    # إعدادات الاستيراد
    EXCEL_FILE = "/path/to/your/file.xlsx"
    BUILDING_ID = 1  # معرّف العمارة
    FLOOR_ID = 1  # معرّف الدور

    print("=" * 60)
    print("🏢 نظام استيراد بيانات التحصيلات")
    print("=" * 60)

    try:
        # إنشاء اتصال
        importer = OdooImporter(ODOO_URL, ODOO_DB, ODOO_USERNAME, ODOO_PASSWORD)

        # قراءة البيانات من Excel
        units_data = importer.parse_excel(EXCEL_FILE)

        # استيراد البيانات
        stats = importer.import_data(units_data, BUILDING_ID, FLOOR_ID)

        print("\n" + "=" * 60)
        print("✓ انتهت العملية بنجاح!")
        print("=" * 60)

    except Exception as e:
        print(f"\n✗ خطأ: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()