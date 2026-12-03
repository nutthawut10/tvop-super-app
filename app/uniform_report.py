"""Uniform admin reports + Excel export matching สรุปผลการสำรวจ uniform 2026."""
from __future__ import annotations

import io
import re
from collections import defaultdict
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import joinedload

from app.models import User, UniformOrder, UniformOrderItem
from app.uniform_catalog import (
    POLO_MEN_SIZES, POLO_WOMEN_SIZES, FEMALE_PANT_SIZES, WAIST_SIZES,
)
STATUS_LABELS = {
    'submitted': 'ส่งคำขอแล้ว',
    'confirmed': 'ยืนยันแล้ว',
    'packing': 'กำลังจัดชุด',
    'ready': 'พร้อมรับ',
    'received': 'รับแล้ว',
    'cancelled': 'ยกเลิก',
}

PANT_TYPE_MAP = {
    ('none', 'thick'): 'ชายไม่จีบหนา',
    ('none', 'thin'): 'ชายไม่จีบบาง',
    ('pleated', 'thin'): 'ชายมีจีบบาง',
    ('pleated', 'thick'): 'ชายมีจีบหนา',
}
PANT_TYPES = ['ชายไม่จีบหนา', 'ชายไม่จีบบาง', 'ชายมีจีบบาง', 'ชายมีจีบหนา']
MALE_PANT_LABELS = {
    'ชายไม่จีบหนา': 'ไม่จีบ ผ้าหนา',
    'ชายไม่จีบบาง': 'ไม่จีบ ผ้าบาง',
    'ชายมีจีบบาง': 'มีจีบ ผ้าบาง',
    'ชายมีจีบหนา': 'มีจีบ ผ้าหนา',
    'กางเกงโรงงานเวสปอยท์': 'โรงงานเวสปอยท์ สีกรม',
    'กางเกงโรงงานเอสแฟร์': 'โรงงานเอสแฟร์ สีกรมท่า',
}
FEMALE_PANT_KINDS = ['กระดุม 1 เม็ด', 'กระดุม 2 เม็ด', 'ทรงกระบอกเล็ก', 'ขาม้า']
FEMALE_PANT_EXTRA = ['วัดตัว']
NAVY = '1E3A5F'
GOLD = 'C4A35A'
CREAM = 'F7F3EC'
RED = '9B1C1C'


def _code(emp_id):
    s = str(emp_id or '').strip()
    if s.endswith('.0') and s.replace('.0', '').isdigit():
        s = s[:-2]
    if s.isdigit():
        return str(int(s))
    return s


def _gender_from_name(name):
    n = name or ''
    if any(h in n for h in ('นางสาว', 'น.ส.', 'นส.', 'นาง')):
        return 'หญิง'
    if n.startswith('นาย') or ' นาย' in n:
        return 'ชาย'
    return ''


def _polo_size_key(product, size_label):
    raw = re.sub(r'^(ชาย|หญิง)\s*', '', (size_label or '').strip())
    gender = (product.gender if product else '') or ''
    prefix = 'หญิง' if gender == 'female' else 'ชาย'
    return f'{prefix} {raw}'.strip()


def _waist(size_label, extra_size=None):
    for src in (extra_size, size_label):
        if not src:
            continue
        m = re.search(r'(\d{2})', str(src))
        if m and 29 <= int(m.group(1)) <= 49:
            return m.group(1)
    return ''


def _pants_type(product):
    """ชนิดกางเกงเอวจากชื่อสินค้าก่อน แล้วค่อยใช้จีบ/ผ้าเมื่อมีค่าจริง

    สินค้าบางรายการถูกเปลี่ยนชื่อแต่สไตล์เดิมยังเป็น slack หรือเว้นจีบ/ผ้าว่าง
    ถ้ายึดสไตล์อย่างเดียว กางเกงมีจีบผ้าหนาจะหาย และกางเกงโรงงานจะไปกองกับไม่จีบผ้าหนา
    """
    if not product or product.category != 'pants' or product.style == 'female_pants':
        return None
    name = ((product.name or '')).replace(' ', '')
    if 'เวสปอย' in name:
        return 'กางเกงโรงงานเวสปอยท์'
    if 'เอสแฟร์' in name:
        return 'กางเกงโรงงานเอสแฟร์'
    if 'มีจีบ' in name and 'บาง' in name:
        return 'ชายมีจีบบาง'
    if 'มีจีบ' in name and 'หนา' in name:
        return 'ชายมีจีบหนา'
    if 'ไม่จีบ' in name and 'บาง' in name:
        return 'ชายไม่จีบบาง'
    if 'ไม่จีบ' in name and 'หนา' in name:
        return 'ชายไม่จีบหนา'
    if 'โรงงาน' in name or product.style == 'factory_pants':
        return (product.name or 'กางเกงโรงงาน').strip()
    if product.pleat and product.fabric:
        return PANT_TYPE_MAP.get((product.pleat, product.fabric))
    if product.style == 'slack':
        return (product.name or 'กางเกงสแล็ค').strip()
    if product.style == 'office_pants':
        return (product.name or 'กางเกงชาย').strip()
    return None


def _female_pants_kind(product):
    """ชื่อสินค้ามาก่อนคอลัมน์กระดุม เพราะข้อมูลนำเข้าบางแถวใส่จำนวนเม็ดไม่ตรงชื่อ"""
    name = ((product.name if product else '') or '').replace(' ', '')
    if 'ขาม้า' in name:
        return 'ขาม้า'
    if 'กระบอก' in name:
        return 'ทรงกระบอกเล็ก'
    if '1เม็ด' in name:
        return 'กระดุม 1 เม็ด'
    if '2เม็ด' in name or '2กระดุม' in name:
        return 'กระดุม 2 เม็ด'
    if product and (product.button_count or 1) == 1:
        return 'กระดุม 1 เม็ด'
    return 'กระดุม 2 เม็ด'


def _female_size(label):
    raw = (label or '').strip()
    key = raw.upper().replace(' ', '')
    aliases = {
        'SS': 'SS', 'S': 'S', 'M': 'M', 'L': 'L', 'XL': 'XL',
        '2XL': '2XL', 'XXL': '2XL', 'SP': 'SP',
    }
    if key in aliases:
        return aliases[key]
    if 'วัด' in raw:
        return 'วัดตัว'
    return raw or 'ไม่ระบุ'


def _pants_text(waist, qty):
    if not waist:
        return ''
    return f'เอว {waist} จำนวน {qty} ตัว'


def infer_gender(user, items=None):
    g = _gender_from_name((user.name or '') if user else '')
    if g:
        return g
    for it in items or []:
        if it.product and it.product.gender == 'female':
            return 'หญิง'
        if it.product and it.product.gender == 'male':
            return 'ชาย'
    return ''


def load_report_orders(campaign=None):
    q = UniformOrder.query.filter(UniformOrder.status != 'cancelled')
    if campaign:
        q = q.filter_by(campaign_id=campaign.id)
    return (
        q.options(
            joinedload(UniformOrder.user),
            joinedload(UniformOrder.items).joinedload(UniformOrderItem.product),
            joinedload(UniformOrder.items).joinedload(UniformOrderItem.variant),
        )
        .order_by(UniformOrder.id)
        .all()
    )


def assemble_uniform_report(campaign=None):
    hemming_fee = (campaign.hemming_fee if campaign else 30) or 30
    orders = load_report_orders(campaign)
    ordered_ids = {o.user_id for o in orders if o.user_id}
    users = User.query.filter_by(is_active=True).order_by(User.department, User.name).all()

    polo_print = []
    pants_print = []
    hemming_rows = []
    set_print = []
    polo_wide = {}
    pants_wide = {}
    female_1 = defaultdict(lambda: defaultdict(int))
    female_2 = defaultdict(lambda: defaultdict(int))
    shop_w = {s: 0 for s in POLO_WOMEN_SIZES}
    shop_m = {s: 0 for s in POLO_MEN_SIZES}
    shop_p1 = {s: 0 for s in FEMALE_PANT_SIZES}
    shop_p2 = {s: 0 for s in FEMALE_PANT_SIZES}
    female_sizes = list(FEMALE_PANT_SIZES) + list(FEMALE_PANT_EXTRA)
    female_matrix = {kind: {s: 0 for s in female_sizes} for kind in FEMALE_PANT_KINDS}
    female_print = []
    pants_matrix = {t: {w: 0 for w in WAIST_SIZES} for t in PANT_TYPES}
    people_with_order = set()
    dept_counts = defaultdict(int)
    remarks = []

    def person_key(user, order):
        return (
            _code(user.employee_id if user else ''),
            (user.name if user else '') or '',
            (user.department if user else '') or '',
            infer_gender(user, order.items if order else None),
            order.id if order else 0,
            order.submitted_at if order else None,
        )

    for order in orders:
        user = order.user
        people_with_order.add(user.id if user else None)
        dept_counts[(user.department if user else '') or '—'] += 1
        code, name, dept, gender, oid, submitted = person_key(user, order)
        pk = code or name
        polo_wide.setdefault(pk, {
            'code': code, 'name': name, 'dept': dept, 'gender': gender,
            'oid': oid, 'submitted': submitted,
            'w': {s: 0 for s in POLO_WOMEN_SIZES},
            'm': {s: 0 for s in POLO_MEN_SIZES},
            'p1': {s: 0 for s in FEMALE_PANT_SIZES},
            'p2': {s: 0 for s in FEMALE_PANT_SIZES},
            'p_note': '',
            'pants_text': {t: '' for t in PANT_TYPES},
        })
        pants_wide.setdefault(pk, {
            'code': code, 'name': name, 'dept': dept, 'gender': gender,
            'cols': {t: '' for t in PANT_TYPES},
        })
        row = polo_wide[pk]
        if gender:
            row['gender'] = gender
        staff_note = (order.note or '').strip()
        shop_note = (order.admin_note or '').strip()
        if shop_note and shop_note not in (row.get('shop_note') or ''):
            prev = row.get('shop_note') or ''
            row['shop_note'] = (prev + ' · ' + shop_note).strip(' ·') if prev else shop_note
        remarks.append({
            'id': order.id,
            'order_no': order.order_no,
            'code': code,
            'name': name,
            'dept': dept,
            'staff': staff_note,
            'shop': shop_note,
            'size': '',
        })

        for it in order.items:
            product = it.product
            qty = it.qty or 0
            if not qty:
                continue
            if product and product.style == 'polo':
                key = _polo_size_key(product, it.size_label)
                polo_print.append({
                    'code': code, 'name': name, 'dept': dept, 'gender': gender or ('หญิง' if product.gender == 'female' else 'ชาย'),
                    'size': key, 'qty': qty, 'shop': shop_note,
                })
                raw = key.replace('หญิง ', '').replace('ชาย ', '')
                if product.gender == 'female' and raw in row['w']:
                    row['w'][raw] += qty
                    shop_w[raw] = shop_w.get(raw, 0) + qty
                elif raw in row['m']:
                    row['m'][raw] += qty
                    shop_m[raw] = shop_m.get(raw, 0) + qty
            elif product and product.style == 'female_pants':
                size = _female_size(it.variant.size_label if it.variant else it.size_label)
                kind = _female_pants_kind(product)
                if kind not in female_matrix:
                    female_matrix[kind] = {s: 0 for s in female_sizes}
                if size not in female_matrix[kind]:
                    female_sizes.append(size)
                    for bucket in female_matrix.values():
                        bucket[size] = 0
                female_matrix[kind][size] += qty
                female_print.append({
                    'code': code, 'name': name, 'dept': dept,
                    'kind': kind, 'size': size, 'qty': qty,
                    'product': product.name or kind,
                    'staff': staff_note,
                    'shop': shop_note,
                })
                one_button = kind == 'กระดุม 1 เม็ด'
                legacy = female_1 if one_button else female_2
                if size in FEMALE_PANT_SIZES:
                    legacy[pk][size] += qty
                    slot = row['p1'] if one_button else row['p2']
                    shop = shop_p1 if one_button else shop_p2
                    slot[size] += qty
                    shop[size] += qty
                else:
                    note = f'{kind} {size} ×{qty}'
                    row['p_note'] = (row['p_note'] + ', ' + note) if row['p_note'] else note
            elif product and product.category == 'pants' and product.style != 'female_pants':
                ptype = _pants_type(product) or (product.name or 'กางเกงชาย')
                waist = _waist(it.size_label, it.extra_size)
                text = _pants_text(waist, qty)
                pants_print.append({
                    'code': code, 'name': name, 'dept': dept, 'type': ptype,
                    'product': product.name or ptype,
                    'detail': text or (it.size_label or ''), 'qty': qty,
                    'hemming': bool(it.want_hemming),
                    'shop': shop_note,
                })
                if ptype not in pants_matrix:
                    pants_matrix[ptype] = {w: 0 for w in WAIST_SIZES}
                prev = pants_wide[pk]['cols'].get(ptype) or ''
                pants_wide[pk]['cols'][ptype] = (prev + ' / ' + text).strip(' /') if prev else text
                row['pants_text'][ptype] = pants_wide[pk]['cols'][ptype]
                if waist in pants_matrix[ptype]:
                    pants_matrix[ptype][waist] += qty
                if it.want_hemming:
                    hemming_rows.append({
                        'code': code, 'name': name, 'dept': dept,
                        'type': ptype or '', 'detail': text or (it.size_label or ''),
                        'qty': qty, 'fee': hemming_fee, 'total': qty * hemming_fee,
                    })
            elif product and product.category == 'set':
                set_print.append({
                    'code': code, 'name': name, 'dept': dept,
                    'product': it.product_name, 'size': it.size_label,
                    'qty': qty, 'hemming': 'ใช่' if it.want_hemming else '',
                    'shop': shop_note,
                })

    polo_print.sort(key=lambda r: (r['dept'], r['name'], r['size']))
    pants_print.sort(key=lambda r: (r['dept'], r['name'], r['type']))
    female_print.sort(key=lambda r: (r['kind'], r['dept'], r['name'], r['size']))
    hemming_rows.sort(key=lambda r: (r['dept'], r['name']))
    set_print.sort(key=lambda r: (r['dept'], r['name'], r['product']))
    size_by_code = {row['code']: row['p_note'] for row in polo_wide.values() if row.get('p_note')}
    for row in remarks:
        row['size'] = size_by_code.get(row['code'], '')
    remarks.sort(key=lambda r: (not (r['shop'] or r['staff'] or r['size']), r['dept'], r['name']))

    polo_sign = [
        {k: r[k] for k in ('code', 'name', 'dept', 'size', 'qty')}
        for r in polo_print
    ]

    missing = []
    for u in users:
        if u.id in ordered_ids:
            continue
        missing.append({
            'dept': u.department or '—',
            'name': u.name,
            'code': _code(u.employee_id),
            'title': u.job_title or '',
        })

    employees = []
    for u in users:
        employees.append({
            'code': _code(u.employee_id),
            'name': u.name,
            'dept': u.department or '',
            'gender': _gender_from_name(u.name),
            'pc': u.job_title or '',
            'position': u.job_title or '',
            'check': 'Yes' if u.id in ordered_ids else 'No',
        })

    overview = build_product_overview(orders)
    hemming_total = sum(r['total'] for r in hemming_rows)
    polo_qty = sum(r['qty'] for r in polo_print)
    pants_qty = sum(r['qty'] for r in pants_print)
    female_kinds = [k for k in FEMALE_PANT_KINDS if k in female_matrix and sum(female_matrix[k].values())]
    female_kinds += [k for k in female_matrix if k not in female_kinds and sum(female_matrix[k].values())]
    female_pants_qty = sum(sum(female_matrix[k].values()) for k in female_kinds)
    extra_male_kinds = [
        t for t in pants_matrix if t not in PANT_TYPES and sum(pants_matrix[t].values())
    ]
    extra_male_kinds.sort()
    pant_columns = list(PANT_TYPES) + extra_male_kinds
    pants_totals = {t: sum(pants_matrix[t].values()) for t in pant_columns}
    male_kinds = [t for t in pant_columns if pants_totals[t]]
    male_sizes = [w for w in WAIST_SIZES if any(pants_matrix[t].get(w) for t in male_kinds)]
    male_size_totals = {
        w: sum(pants_matrix[t].get(w, 0) for t in male_kinds) for w in male_sizes
    }

    return {
        'year': (campaign.year if campaign else datetime.now().year) or datetime.now().year,
        'campaign_title': campaign.title if campaign else 'เครื่องแบบพนักงาน',
        'hemming_fee': hemming_fee,
        'kpis': {
            'orders': len(orders),
            'people': len([x for x in people_with_order if x]),
            'polo_qty': polo_qty,
            'pants_qty': pants_qty,
            'female_pants_qty': female_pants_qty,
            'set_qty': sum(r['qty'] for r in set_print),
            'hemming_total': hemming_total,
            'hemming_pcs': sum(r['qty'] for r in hemming_rows),
            'missing': len(missing),
            'staff': len(users),
            'notes': sum(1 for r in remarks if r['shop'] or r['staff'] or r['size']),
            'shirt_units': overview['shirts'],
            'pants_units': overview['pants'],
            'overview_ok': overview['check']['ok'],
        },
        'overview': overview,
        'polo_print': polo_print,
        'polo_sign': polo_sign,
        'pants_print': pants_print,
        'hemming_rows': hemming_rows,
        'set_print': set_print,
        'polo_wide': sorted(polo_wide.values(), key=lambda r: (r['dept'], r['name'])),
        'pants_wide': sorted(pants_wide.values(), key=lambda r: (r['dept'], r['name'])),
        'shop_w': shop_w,
        'shop_m': shop_m,
        'shop_p1': shop_p1,
        'shop_p2': shop_p2,
        'shop_w_total': sum(shop_w.values()),
        'shop_m_total': sum(shop_m.values()),
        'shop_p1_total': sum(shop_p1.values()),
        'shop_p2_total': sum(shop_p2.values()),
        'pants_matrix': pants_matrix,
        'pants_totals': pants_totals,
        'pant_columns': pant_columns,
        'extra_male_kinds': extra_male_kinds,
        'male_kinds': male_kinds,
        'male_labels': MALE_PANT_LABELS,
        'male_sizes': male_sizes,
        'male_size_totals': male_size_totals,
        'male_qty': sum(pants_totals[t] for t in male_kinds),
        'female_matrix': female_matrix,
        'female_kinds': female_kinds,
        'female_sizes': female_sizes,
        'female_totals': {k: sum(female_matrix[k].values()) for k in female_kinds},
        'female_size_totals': {
            s: sum(female_matrix[k].get(s, 0) for k in female_kinds) for s in female_sizes
        },
        'female_print': female_print,
        'dept_rows': sorted(dept_counts.items(), key=lambda x: (-x[1], x[0])),
        'missing': missing,
        'employees': employees,
        'orders': orders,
        'remarks': remarks,
        'sizes': {
            'polo_w': POLO_WOMEN_SIZES,
            'polo_m': POLO_MEN_SIZES,
            'waist': WAIST_SIZES,
            'female': FEMALE_PANT_SIZES,
            'female_report': female_sizes,
            'pant_types': pant_columns,
            'office_pant_types': PANT_TYPES,
        },
        'excel_sheets': [
            ('สรุป Overview', 'สรุปจำนวนสินค้า ชุดแตกเป็นเสื้อและกางเกง พร้อมตรวจยอดกับคำขอ'),
            ('โปโล ForPrint', 'รายชื่อ+ไซซ์เสื้อโปโล สำหรับพิมพ์จ่าย'),
            ('โปโล ลงชื่อ', 'แบบฟอร์มลงชื่อรับเสื้อโปโล'),
            ('เสื้อโปโล', 'ตารางไซซ์โปโลหญิง/ชาย รายคน'),
            ('กางเกงชาย ForPrint', 'รายชื่อกางเกงสำนักงานชาย สำหรับพิมพ์'),
            ('เกงเกงชาย', 'รวมประเภทกางเกงชายรายคน'),
            ('EmployeeActive', 'พนักงานทั้งหมด และสถานะเลือกไซซ์'),
            ('ขนาดชุดที่เลือก', 'ตารางรวมไซซ์เสื้อ+กางเกง รายคน'),
            ('คนยังไม่เลือก Size', 'พนักงานที่ยังไม่มีคำขอ'),
            ('ขนาดชุดที่เลือก (ส่งร้าน)', 'ตารางไซซ์พร้อมแผนก สำหรับส่งร้าน'),
            ('สรุปส่งร้าน', 'ยอดโปโลหญิง/ชาย แยกไซซ์'),
            ('สรุปกางเกงสำนักงานชาย', 'ยอดเอว ไม่จีบ/มีจีบ และกางเกงโรงงาน แยกตามชื่อสินค้า'),
            ('สรุปกางเกงหญิง', 'จำนวนกางเกงผู้หญิง แยกแบบและไซซ์ รวมวัดตัว'),
            ('จ่ายค่าตัดขากางเกงขาย', f'เบิกค่าตัดขา ตัวละ {hemming_fee} บาท'),
            ('ชุดเซ็ต ForPrint', 'ซาฟารี / จั๊ม / กั๊ก / หมี'),
            ('คำขอชุด', 'รายการคำขอในระบบ'),
            ('หมายเหตุ', 'หมายเหตุพนักงาน หมายเหตุส่งร้าน และไซซ์พิเศษ'),
        ],
    }


KIND_ORDER = ('เสื้อ', 'กางเกง', 'ชุด')
KIND_RULE = {
    'เสื้อ': 'ระบุจำนวนเสื้อ',
    'กางเกง': 'ระบุจำนวนกางเกง',
    'ชุด': '1 ชุดแตกเป็นเสื้อและกางเกง',
}


def _item_kind(item):
    product = item.product
    category = (product.category if product else '') or ''
    counts = (item.counts_as or (product.counts_as if product else '') or '').strip()
    if category == 'set' or counts == 'both':
        return 'ชุด'
    if category == 'pants' or counts == 'pants':
        return 'กางเกง'
    return 'เสื้อ'


def _item_units(item):
    """หน่วยเสื้อ/กางเกงต่อ 1 ชิ้น ตามที่บันทึกในคำขอ"""
    product = item.product
    shirts = item.shirt_units
    pants = item.pants_units
    if shirts is None and product is not None:
        shirts = product.shirt_units
    if pants is None and product is not None:
        pants = product.pants_units
    shirts = int(shirts or 0)
    pants = int(pants or 0)
    if shirts == 0 and pants == 0 and product is not None:
        shirts = int(product.shirt_units or 0)
        pants = int(product.pants_units or 0)
    if shirts == 0 and pants == 0:
        kind = _item_kind(item)
        if kind == 'ชุด':
            return 1, 1
        if kind == 'กางเกง':
            return 0, 1
        return 1, 0
    return shirts, pants


def _split_uniform_size(kind, label):
    label = (label or '').strip() or '—'
    if kind == 'เสื้อ':
        return label, '—'
    if kind == 'กางเกง':
        return '—', label
    found = re.search(r'เอว\s*\d+', label)
    if not found:
        return label, '—'
    pants = re.sub(r'\s+', ' ', found.group(0))
    shirt = (label[:found.start()] + ' ' + label[found.end():]).strip()
    shirt = re.sub(r'(?:\s*·\s*){2,}', ' · ', shirt).strip(' ·')
    return shirt or '—', pants


def build_product_overview(orders):
    """สรุปจำนวนสินค้า ทั้งรอบ ชุดถูกแตกเป็นเสื้อและกางเกง"""
    products = {}
    sizes = {}
    lines = []
    mismatches = []
    shirts = pants = pieces = 0
    order_shirts = order_pants = 0
    for order in orders:
        user = order.user
        dept = ((user.department if user else '') or '—')
        got_s = got_p = 0
        for it in order.items:
            qty = int(it.qty or 0)
            if qty <= 0:
                continue
            kind = _item_kind(it)
            each_s, each_p = _item_units(it)
            line_s = each_s * qty
            line_p = each_p * qty
            got_s += line_s
            got_p += line_p
            pieces += qty
            shirts += line_s
            pants += line_p
            product_name = (it.product_name or (it.product.name if it.product else '') or 'ไม่ระบุสินค้า').strip()
            shirt_size, pants_size = _split_uniform_size(kind, it.size_label)
            pid = it.product_id or 0
            pkey = (kind, pid, product_name)
            bucket = products.get(pkey)
            if bucket is None:
                bucket = products[pkey] = {
                    'name': product_name, 'kind': kind,
                    'pieces': 0, 'shirts': 0, 'pants': 0, 'pairs': set(),
                }
            bucket['pieces'] += qty
            bucket['shirts'] += line_s
            bucket['pants'] += line_p
            bucket['pairs'].add((each_s, each_p))
            skey = (kind, pid, product_name, shirt_size, pants_size)
            size_bucket = sizes.get(skey)
            if size_bucket is None:
                size_bucket = sizes[skey] = {
                    'name': product_name, 'kind': kind,
                    'shirt_size': shirt_size, 'pants_size': pants_size,
                    'pieces': 0, 'shirts': 0, 'pants': 0,
                }
            size_bucket['pieces'] += qty
            size_bucket['shirts'] += line_s
            size_bucket['pants'] += line_p
            lines.append({
                'dept': dept,
                'product': product_name,
                'kind': kind,
                'qty': qty,
                'shirts': line_s,
                'pants': line_p,
            })
        stored_s = int(order.shirt_total or 0)
        stored_p = int(order.pants_total or 0)
        order_shirts += stored_s
        order_pants += stored_p
        if got_s != stored_s or got_p != stored_p:
            mismatches.append({
                'order_no': order.order_no,
                'code': _code(user.employee_id) if user else '',
                'name': (user.name if user else '') or '',
                'dept': dept,
                'shirts_order': stored_s,
                'shirts_items': got_s,
                'pants_order': stored_p,
                'pants_items': got_p,
            })
    product_rows = []
    for bucket in products.values():
        pairs = bucket.pop('pairs')
        if len(pairs) == 1:
            each_s, each_p = next(iter(pairs))
        else:
            each_s = each_p = None
        bucket['shirt_each'] = each_s
        bucket['pants_each'] = each_p
        product_rows.append(bucket)
    product_rows.sort(key=lambda r: (KIND_ORDER.index(r['kind']), r['name']))
    size_rows = sorted(sizes.values(), key=lambda r: (
        KIND_ORDER.index(r['kind']), r['name'], r['shirt_size'], r['pants_size'],
    ))
    kind_rows = []
    for kind in KIND_ORDER:
        matched = [r for r in product_rows if r['kind'] == kind]
        kind_rows.append({
            'kind': kind,
            'rule': KIND_RULE[kind],
            'pieces': sum(r['pieces'] for r in matched),
            'shirts': sum(r['shirts'] for r in matched),
            'pants': sum(r['pants'] for r in matched),
        })
    return {
        'orders': len(orders),
        'pieces': pieces,
        'shirts': shirts,
        'pants': pants,
        'set_pieces': next(r['pieces'] for r in kind_rows if r['kind'] == 'ชุด'),
        'kinds': kind_rows,
        'products': product_rows,
        'sizes': size_rows,
        'lines': lines,
        'check': {
            'ok': shirts == order_shirts and pants == order_pants and not mismatches,
            'shirts_items': shirts,
            'pants_items': pants,
            'shirts_orders': order_shirts,
            'pants_orders': order_pants,
            'shirts_diff': shirts - order_shirts,
            'pants_diff': pants - order_pants,
            'mismatch_count': len(mismatches),
            'mismatches': mismatches,
        },
    }


def viz_payload(data):
    """JSON for the report dashboard. Same rows as the Excel workbook."""

    def nz_map(src):
        return {k: int(v) for k, v in (src or {}).items() if v}

    pants = []
    for r in data['pants_print']:
        found = re.search(r'(\d{2})', r.get('detail') or '')
        waist = ''
        if found and 29 <= int(found.group(1)) <= 49:
            waist = found.group(1)
        pants.append({
            'who': r['code'] or r['name'],
            'dept': r['dept'] or '—',
            'type': r['type'] or 'กางเกงชาย',
            'qty': int(r['qty'] or 0),
            'waist': waist,
            'hemming': bool(r['hemming']),
        })

    orders = []
    for order in data['orders']:
        user = order.user
        orders.append({
            'dept': (user.department if user else '') or '—',
            'status': STATUS_LABELS.get(order.status, order.status),
            'shirts': int(order.shirt_total or 0),
            'pants': int(order.pants_total or 0),
            'hemming': int(order.hemming_amount or 0),
            'month': order.submitted_at.strftime('%Y-%m') if order.submitted_at else '',
        })

    return {
        'year': data['year'],
        'campaign': data['campaign_title'],
        'fee': data['hemming_fee'],
        'sheets': [{'name': name, 'hint': hint} for name, hint in data['excel_sheets']],
        'sizes': data['sizes'],
        'polo': [
            {
                'who': r['code'] or r['name'],
                'dept': r['dept'] or '—',
                'gender': r['gender'] or 'ไม่ระบุ',
                'size': r['size'],
                'qty': int(r['qty'] or 0),
            }
            for r in data['polo_print']
        ],
        'pants': pants,
        'female_pants': [
            {
                'who': r['code'] or r['name'],
                'dept': r['dept'] or '—',
                'kind': r['kind'],
                'size': r['size'],
                'qty': int(r['qty'] or 0),
            }
            for r in data['female_print']
        ],
        'hemming': [
            {
                'who': r['code'] or r['name'],
                'dept': r['dept'] or '—',
                'type': r['type'] or '—',
                'qty': int(r['qty'] or 0),
                'total': int(r['total'] or 0),
            }
            for r in data['hemming_rows']
        ],
        'sets': [
            {
                'who': r['code'] or r['name'],
                'dept': r['dept'] or '—',
                'product': r['product'] or '—',
                'size': r['size'] or '—',
                'qty': int(r['qty'] or 0),
                'hemming': r['hemming'] == 'ใช่',
            }
            for r in data['set_print']
        ],
        'employees': [
            {
                'dept': r['dept'] or '—',
                'gender': r['gender'] or 'ไม่ระบุ',
                'check': r['check'],
            }
            for r in data['employees']
        ],
        'missing': [{'dept': r['dept'] or '—'} for r in data['missing']],
        'people': [
            {
                'who': r['code'] or r['name'],
                'dept': r['dept'] or '—',
                'gender': r['gender'] or 'ไม่ระบุ',
                'w': nz_map(r['w']),
                'm': nz_map(r['m']),
                'p1': nz_map(r['p1']),
                'p2': nz_map(r['p2']),
            }
            for r in data['polo_wide']
        ],
        'orders': orders,
        'overview_lines': [
            {
                'dept': r['dept'] or '—',
                'product': r['product'],
                'kind': r['kind'],
                'qty': int(r['qty'] or 0),
                'shirts': int(r['shirts'] or 0),
                'pants': int(r['pants'] or 0),
            }
            for r in data['overview']['lines']
        ],
    }


def _font(bold=False, color='FFFFFF', size=11, name='Calibri'):
    return Font(name=name, bold=bold, color=color, size=size)


def _fill(hex_color):
    return PatternFill('solid', fgColor=hex_color)


def _border():
    s = Side(style='thin', color='C4C0B8')
    return Border(left=s, right=s, top=s, bottom=s)


def _center():
    return Alignment(horizontal='center', vertical='center', wrap_text=True)


def _left():
    return Alignment(horizontal='left', vertical='center', wrap_text=True)


def _style_header(ws, row, cols, fill_hex=NAVY):
    for c in range(1, cols + 1):
        cell = ws.cell(row, c)
        cell.fill = _fill(fill_hex)
        cell.font = _font(True, 'FFFFFF', 11)
        cell.alignment = _center()
        cell.border = _border()


def _style_row(ws, row, cols, alt=False):
    bg = 'FBF8F2' if alt else 'FFFFFF'
    for c in range(1, cols + 1):
        cell = ws.cell(row, c)
        cell.border = _border()
        cell.fill = _fill(bg)
        cell.alignment = _left() if c <= 4 else _center()


def _widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _append_blank_filter(ws, header_row=1):
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = f'A{header_row + 1}'
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f'1:{header_row}'
    ws.page_setup.paperSize = ws.PAPERSIZE_A4


def _join_note(row):
    parts = []
    for key in ('staff', 'shop'):
        text = (row.get(key) or '').strip()
        if text and text not in parts:
            parts.append(text)
    return ' · '.join(parts) or None


def _mark_note(ws, row, col, text):
    if not (text or '').strip():
        return
    cell = ws.cell(row, col)
    cell.fill = _fill('FFF4D6')
    cell.alignment = _left()


def _write_remark_sheet(wb, data):
    """ชีตที่ร้านตัดเปิดทีเดียวแล้วเห็นเฉพาะคนที่มีหมายเหตุ"""
    ws = wb.create_sheet('หมายเหตุ')
    ws.merge_cells('A1:G1')
    ws['A1'] = f"หมายเหตุส่งร้าน · {data.get('campaign_title') or ''}"
    ws['A1'].font = _font(True, 'FFFFFF', 14)
    ws['A1'].fill = _fill(NAVY)
    ws['A1'].alignment = _left()
    for c in range(1, 8):
        ws.cell(1, c).fill = _fill(NAVY)
    headers = ['เลขที่', 'รหัส', 'ชื่อ-สกุล', 'แผนก', 'หมายเหตุพนักงาน', 'หมายเหตุส่งร้าน', 'ไซซ์พิเศษ']
    ws.append(headers)
    _style_header(ws, 2, 7)
    rows = [r for r in data.get('remarks') or [] if r.get('shop') or r.get('staff') or r.get('size')]
    for i, r in enumerate(rows):
        ws.append([r['order_no'], r['code'], r['name'], r['dept'], r['staff'] or None, r['shop'] or None, r['size'] or None])
        _style_row(ws, i + 3, 7, i % 2)
        _mark_note(ws, i + 3, 6, r.get('shop'))
    if not rows:
        ws.append(['', '', 'ยังไม่มีหมายเหตุในรอบนี้', '', '', '', ''])
    _widths(ws, [16, 12, 28, 24, 36, 40, 28])
    ws.freeze_panes = 'A3'
    ws.auto_filter.ref = f'A2:G{max(3, ws.max_row)}'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_setup.paperSize = ws.PAPERSIZE_A4


def _ov_text(value):
    if value is None:
        return 'หลายค่า'
    return value


def _ov_row(ws, row, cols, alt=False, text_until=1):
    bg = 'FBF8F2' if alt else 'FFFFFF'
    for c in range(1, cols + 1):
        cell = ws.cell(row, c)
        cell.border = _border()
        cell.fill = _fill(bg)
        cell.alignment = _left() if c <= text_until else _center()
        if isinstance(cell.value, int):
            cell.number_format = '#,##0'


def _ov_total(ws, row, cols):
    for c in range(1, cols + 1):
        cell = ws.cell(row, c)
        cell.fill = _fill(GOLD)
        cell.font = _font(True, NAVY, 11)
        cell.alignment = _left() if c == 1 else _center()
        cell.border = _border()
        if isinstance(cell.value, int):
            cell.number_format = '#,##0'


def _ov_section(ws, row, cols, title):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=cols)
    for c in range(1, cols + 1):
        cell = ws.cell(row, c)
        cell.fill = _fill(NAVY)
        cell.border = _border()
    ws.cell(row, 1).value = title
    ws.cell(row, 1).font = _font(True, 'FFFFFF', 13)
    ws.cell(row, 1).alignment = _left()
    return row + 1


def _ov_headers(ws, row, headers):
    for c, header in enumerate(headers, 1):
        ws.cell(row, c).value = header
    _style_header(ws, row, len(headers))
    return row + 1


def _write_overview_sheet(ws, data):
    """ชีตแรก: สรุปจำนวนสินค้า และตรวจยอดเสื้อ/กางเกงกับคำขอ"""
    overview = data['overview']
    check = overview['check']
    ws.title = 'สรุป Overview'
    ws.sheet_properties.tabColor = GOLD
    ws.merge_cells('A1:H1')
    ws['A1'] = f"สรุป Overview · {data.get('campaign_title') or ''}"
    ws['A1'].font = _font(True, 'FFFFFF', 16)
    ws['A1'].fill = _fill(NAVY)
    ws['A1'].alignment = _left()
    ws.merge_cells('A2:H2')
    ws['A2'] = 'เสื้อระบุจำนวนเสื้อ · กางเกงระบุจำนวนกางเกง · ชุดแตกเป็นทั้งเสื้อและกางเกงตามหน่วยต่อชิ้น'
    ws['A2'].font = _font(False, NAVY, 11)
    ws['A2'].fill = _fill(CREAM)
    ws['A2'].alignment = _left()
    for c in range(1, 9):
        ws.cell(1, c).fill = _fill(NAVY)
        ws.cell(2, c).fill = _fill(CREAM)
    ws.row_dimensions[1].height = 26
    ws.row_dimensions[2].height = 22

    labels = ['คำขอ', 'ชิ้นที่สั่ง', 'รวมเสื้อ', 'รวมกางเกง', 'จำนวนชุด', 'ตรวจเสื้อ', 'ตรวจกางเกง', 'สถานะ']
    shirt_state = 'ตรง' if check['shirts_diff'] == 0 else f"ต่าง {check['shirts_diff']:+d}"
    pants_state = 'ตรง' if check['pants_diff'] == 0 else f"ต่าง {check['pants_diff']:+d}"
    status = 'ตรงกับคำขอ' if check['ok'] else f"ไม่ตรง {check['mismatch_count']} คำขอ"
    values = [
        overview['orders'], overview['pieces'], overview['shirts'], overview['pants'],
        overview['set_pieces'], shirt_state, pants_state, status,
    ]
    for c, label in enumerate(labels, 1):
        cell = ws.cell(4, c, label)
        cell.fill = _fill(NAVY)
        cell.font = _font(True)
        cell.alignment = _center()
        cell.border = _border()
    for c, value in enumerate(values, 1):
        cell = ws.cell(5, c, value)
        cell.font = _font(True, NAVY, 14)
        cell.alignment = _center()
        cell.border = _border()
        cell.fill = _fill('E7F6EC' if check['ok'] else 'FDECEC')
        if isinstance(value, int):
            cell.number_format = '#,##0'
    ws.row_dimensions[5].height = 24

    row = 7
    row = _ov_section(ws, row, 5, 'สรุปตามประเภท')
    headers = ['ประเภท', 'จำนวนชิ้น', 'รวมเสื้อ', 'รวมกางเกง', 'เกณฑ์']
    row = _ov_headers(ws, row, headers)
    for i, kind in enumerate(overview['kinds']):
        ws.cell(row, 1, kind['kind'])
        ws.cell(row, 2, kind['pieces'])
        ws.cell(row, 3, kind['shirts'])
        ws.cell(row, 4, kind['pants'])
        ws.cell(row, 5, kind['rule'])
        _ov_row(ws, row, 5, i % 2, text_until=1)
        row += 1
    ws.cell(row, 1, 'รวม')
    ws.cell(row, 2, overview['pieces'])
    ws.cell(row, 3, overview['shirts'])
    ws.cell(row, 4, overview['pants'])
    ws.cell(row, 5, '')
    _ov_total(ws, row, 5)

    row += 2
    row = _ov_section(ws, row, 8, 'สรุปรายสินค้า')
    headers = ['ลำดับ', 'สินค้า', 'ประเภท', 'จำนวนชิ้น', 'เสื้อต่อชิ้น', 'กางเกงต่อชิ้น', 'รวมเสื้อ', 'รวมกางเกง']
    row = _ov_headers(ws, row, headers)
    for i, item in enumerate(overview['products'], 1):
        ws.cell(row, 1, i)
        ws.cell(row, 2, item['name'])
        ws.cell(row, 3, item['kind'])
        ws.cell(row, 4, item['pieces'])
        ws.cell(row, 5, _ov_text(item['shirt_each']))
        ws.cell(row, 6, _ov_text(item['pants_each']))
        ws.cell(row, 7, item['shirts'])
        ws.cell(row, 8, item['pants'])
        _ov_row(ws, row, 8, i % 2, text_until=2)
        row += 1
    if not overview['products']:
        ws.cell(row, 2, 'ยังไม่มีคำขอในรอบนี้')
        _ov_row(ws, row, 8, text_until=2)
        row += 1
    else:
        ws.cell(row, 2, 'รวม')
        ws.cell(row, 4, overview['pieces'])
        ws.cell(row, 7, overview['shirts'])
        ws.cell(row, 8, overview['pants'])
        _ov_total(ws, row, 8)
        row += 1

    row += 1
    row = _ov_section(ws, row, 7, 'สรุปแยกไซซ์')
    headers = ['สินค้า', 'ประเภท', 'ไซซ์เสื้อ', 'ไซซ์กางเกง', 'จำนวนชิ้น', 'รวมเสื้อ', 'รวมกางเกง']
    row = _ov_headers(ws, row, headers)
    for i, item in enumerate(overview['sizes']):
        ws.cell(row, 1, item['name'])
        ws.cell(row, 2, item['kind'])
        ws.cell(row, 3, item['shirt_size'])
        ws.cell(row, 4, item['pants_size'])
        ws.cell(row, 5, item['pieces'])
        ws.cell(row, 6, item['shirts'])
        ws.cell(row, 7, item['pants'])
        _ov_row(ws, row, 7, i % 2, text_until=4)
        row += 1
    if overview['sizes']:
        ws.cell(row, 1, 'รวม')
        ws.cell(row, 5, sum(item['pieces'] for item in overview['sizes']))
        ws.cell(row, 6, sum(item['shirts'] for item in overview['sizes']))
        ws.cell(row, 7, sum(item['pants'] for item in overview['sizes']))
        _ov_total(ws, row, 7)
        row += 1

    row += 1
    row = _ov_section(ws, row, 5, 'ตรวจความถูกต้อง')
    headers = ['รายการ', 'จากสินค้า', 'จากคำขอ', 'ส่วนต่าง', 'ผล']
    row = _ov_headers(ws, row, headers)
    audits = [
        ('รวมเสื้อ', check['shirts_items'], check['shirts_orders'], check['shirts_diff']),
        ('รวมกางเกง', check['pants_items'], check['pants_orders'], check['pants_diff']),
    ]
    for i, (label, left, right, diff) in enumerate(audits):
        ok = diff == 0
        ws.cell(row, 1, label)
        ws.cell(row, 2, left)
        ws.cell(row, 3, right)
        ws.cell(row, 4, diff)
        ws.cell(row, 5, 'ตรง' if ok else 'ไม่ตรง')
        _ov_row(ws, row, 5, i % 2, text_until=1)
        ws.cell(row, 5).fill = _fill('E7F6EC' if ok else 'FDECEC')
        ws.cell(row, 5).font = _font(True, '166534' if ok else RED, 11)
        row += 1

    row += 1
    if check['mismatches']:
        row = _ov_section(ws, row, 8, 'คำขอที่ยอดไม่ตรง')
        headers = ['เลขที่', 'รหัส', 'ชื่อ', 'แผนก', 'เสื้อในคำขอ', 'เสื้อจากสินค้า', 'กางเกงในคำขอ', 'กางเกงจากสินค้า']
        row = _ov_headers(ws, row, headers)
        for i, item in enumerate(check['mismatches']):
            ws.cell(row, 1, item['order_no'])
            ws.cell(row, 2, item['code'])
            ws.cell(row, 3, item['name'])
            ws.cell(row, 4, item['dept'])
            ws.cell(row, 5, item['shirts_order'])
            ws.cell(row, 6, item['shirts_items'])
            ws.cell(row, 7, item['pants_order'])
            ws.cell(row, 8, item['pants_items'])
            _ov_row(ws, row, 8, i % 2, text_until=4)
            row += 1
    else:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
        ws.cell(row, 1, 'ทุกคำขอยอดเสื้อและกางเกงตรงกับรายการสินค้า')
        ws.cell(row, 1).font = _font(True, '166534', 12)
        ws.cell(row, 1).fill = _fill('E7F6EC')
        for c in range(1, 6):
            ws.cell(row, c).fill = _fill('E7F6EC')
            ws.cell(row, c).border = _border()

    _widths(ws, [28, 36, 22, 18, 16, 16, 16, 18])
    ws.freeze_panes = 'A4'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.horizontalCentered = True
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = '1:2'
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.oddHeader.left.text = data.get('campaign_title') or ''
    ws.oddFooter.right.text = 'สรุป Overview'


def build_survey_workbook(data):
    """Workbook matching สรุปผลการสำรวจ uniform 2026 sheet layout."""
    wb = Workbook()
    _write_overview_sheet(wb.active, data)
    year = data['year']
    fee = data['hemming_fee']

    # 1. โปโล ForPrint
    ws = wb.create_sheet('โปโล ForPrint')
    headers = ['รหัส', 'ชื่อ-สกุล', 'แผนก', 'เพศ', 'ขนาด', 'จำนวน', 'หมายเหตุ']
    ws.append(headers)
    _style_header(ws, 1, 7)
    for i, r in enumerate(data['polo_print']):
        ws.append([r['code'], r['name'], r['dept'], r['gender'], r['size'], r['qty'], r.get('shop') or None])
        _style_row(ws, i + 2, 7, i % 2)
        _mark_note(ws, i + 2, 7, r.get('shop'))
    _widths(ws, [12, 28, 28, 10, 14, 10, 36])
    _append_blank_filter(ws)

    # 2. โปโล ลงชื่อ
    ws = wb.create_sheet('โปโล ลงชื่อ')
    ws.merge_cells('A1:F1')
    ws['A1'] = f'แบบฟอร์มลงชื่อรับเสื้อโปโล ชาย-หญิง {year}'
    ws['A1'].font = _font(True, 'FFFFFF', 14)
    ws['A1'].fill = _fill(NAVY)
    ws['A1'].alignment = _center()
    for c in range(1, 7):
        ws.cell(1, c).fill = _fill(NAVY)
        ws.cell(1, c).border = _border()
    ws.append(['รหัส', 'ชื่อ-สกุล', 'แผนก', 'ขนาด', 'จำนวน', 'ลงชื่อ'])
    _style_header(ws, 2, 6)
    for i, r in enumerate(data['polo_sign']):
        ws.append([r['code'], r['name'], r['dept'], r['size'], r['qty'], ''])
        _style_row(ws, i + 3, 6, i % 2)
    _widths(ws, [12, 28, 28, 14, 10, 16])
    ws.freeze_panes = 'A3'
    ws.auto_filter.ref = f'A2:F{max(3, ws.max_row)}'

    # 3. เสื้อโปโล (pivot)
    ws = wb.create_sheet('เสื้อโปโล')
    w_sizes, m_sizes = POLO_WOMEN_SIZES, POLO_MEN_SIZES
    ws.merge_cells(start_row=1, start_column=7, end_row=1, end_column=16)
    ws.merge_cells(start_row=1, start_column=18, end_row=1, end_column=26)
    ws['G1'] = 'เสื้อโปโลหญิง'
    ws['R1'] = 'เสื้อโปโลชาย'
    for cell in (ws['G1'], ws['R1']):
        cell.fill = _fill(GOLD)
        cell.font = _font(True, NAVY, 12)
        cell.alignment = _center()
    headers = ['รหัส', 'ชื่อ-สกุล', 'แผนก', 'เพศ', 'Id', 'เวลาที่เสร็จสมบูรณ์']
    headers += [f'หญิง {s}' for s in w_sizes] + ['รวมเสื้อโปโลหญิง']
    headers += [f'ชาย {s}' for s in m_sizes] + ['รวมเสื้อโปโลชาย']
    ws.append(headers)
    _style_header(ws, 2, len(headers))
    totals_w = {s: 0 for s in w_sizes}
    totals_m = {s: 0 for s in m_sizes}
    for i, r in enumerate(data['polo_wide']):
        sum_w = sum(r['w'].values())
        sum_m = sum(r['m'].values())
        row = [r['code'], r['name'], r['dept'], r['gender'], r['oid'] or '',
               r['submitted'].strftime('%Y-%m-%d %H:%M') if r['submitted'] else '']
        row += [r['w'][s] or None for s in w_sizes] + [sum_w]
        row += [r['m'][s] or None for s in m_sizes] + [sum_m]
        ws.append(row)
        _style_row(ws, i + 3, len(headers), i % 2)
        for s in w_sizes:
            totals_w[s] += r['w'][s]
        for s in m_sizes:
            totals_m[s] += r['m'][s]
    total_row = ['', 'รวม', '', '', '', ''] + [totals_w[s] for s in w_sizes] + [sum(totals_w.values())]
    total_row += [totals_m[s] for s in m_sizes] + [sum(totals_m.values())]
    ws.append(total_row)
    _style_header(ws, ws.max_row, len(headers), GOLD)
    for c in range(1, len(headers) + 1):
        ws.cell(ws.max_row, c).font = _font(True, NAVY, 11)
    _widths(ws, [12, 28, 24, 10, 10, 20] + [8] * (len(headers) - 6))
    ws.freeze_panes = 'A3'

    # 4. กางเกงชาย ForPrint
    ws = wb.create_sheet('กางเกงชาย ForPrint')
    headers = ['ID', 'รหัส', 'ชื่อ-สกุล', 'แผนก', 'ประเภท', 'ขนาด/จำนวน', 'หมายเหตุ']
    ws.append(headers)
    _style_header(ws, 1, 7)
    for i, r in enumerate(data['pants_print']):
        ws.append([i + 1, r['code'], r['name'], r['dept'], r['type'], r['detail'], r.get('shop') or None])
        _style_row(ws, i + 2, 7, i % 2)
        _mark_note(ws, i + 2, 7, r.get('shop'))
    _widths(ws, [8, 12, 28, 28, 28, 28, 36])
    _append_blank_filter(ws)

    # 5. เกงเกงชาย (original sheet name)
    ws = wb.create_sheet('เกงเกงชาย')
    pant_columns = data['pant_columns']
    ws.merge_cells(start_row=1, start_column=5, end_row=1, end_column=4 + len(pant_columns))
    ws['E1'] = 'กางเกงชาย'
    ws['E1'].fill = _fill(GOLD)
    ws['E1'].font = _font(True, NAVY, 12)
    ws['E1'].alignment = _center()
    headers = ['รหัส', 'ชื่อ-สกุล', 'แผนก', 'เพศ'] + [data['male_labels'].get(t, t) for t in pant_columns]
    ws.append(headers)
    _style_header(ws, 2, len(headers))
    for i, r in enumerate(data['pants_wide']):
        ws.append([r['code'], r['name'], r['dept'], r['gender']] + [r['cols'].get(t, '') for t in pant_columns])
        _style_row(ws, i + 3, len(headers), i % 2)
    _widths(ws, [12, 28, 24, 10] + [22] * len(pant_columns))
    ws.freeze_panes = 'A3'

    # 6. EmployeeActive
    ws = wb.create_sheet('EmployeeActive')
    headers = ['รหัสพนักงาน', 'ชื่อ-สกุล', 'Department TH', 'เพศ', 'PC TH', 'กะ', 'Position', 'Group TH', 'Division TH', 'Section TH', 'Year Retire', 'Check']
    ws.append(headers)
    _style_header(ws, 1, len(headers))
    for i, r in enumerate(data['employees']):
        ws.append([r['code'], r['name'], r['dept'], r['gender'], r['pc'], '', r['position'], '', '', '', '', r['check']])
        _style_row(ws, i + 2, len(headers), i % 2)
    _widths(ws, [14, 28, 28, 10, 22, 10, 28, 16, 16, 16, 12, 10])
    _append_blank_filter(ws)

    # 7. ขนาดชุดที่เลือก
    _write_size_choice_sheet(wb, 'ขนาดชุดที่เลือก', data, include_dept=False)

    # 8. คนยังไม่เลือก Size
    ws = wb.create_sheet('คนยังไม่เลือก Size')
    ws.append(['Department TH', 'ชื่อ-สกุล', 'รหัส', 'ตำแหน่ง'])
    _style_header(ws, 1, 4)
    current_dept = None
    n = 0
    for r in data['missing']:
        ws.append([r['dept'], r['name'], r['code'], r['title']])
        n += 1
        _style_row(ws, n + 1, 4, n % 2)
    ws.append(['รวม', '', n, ''])
    _style_header(ws, ws.max_row, 4, GOLD)
    ws.cell(ws.max_row, 1).font = _font(True, NAVY, 11)
    _widths(ws, [28, 28, 12, 28])
    _append_blank_filter(ws)

    # 9. ขนาดชุดที่เลือก (ส่งร้าน)
    _write_size_choice_sheet(wb, 'ขนาดชุดที่เลือก (ส่งร้าน)', data, include_dept=True)

    # 10. สรุปส่งร้าน
    _write_shop_summary(wb, data)

    # 11. สรุปกางเกงสำนักงานชาย
    _write_pants_summary(wb, data)
    _write_female_pants_summary(wb, data)

    # 12. จ่ายค่าตัดขากางเกงขาย
    ws = wb.create_sheet('จ่ายค่าตัดขากางเกงขาย')
    ws.merge_cells('A1:I1')
    be_year = year + 543 if year < 2500 else year
    ws['A1'] = f'เอกสารการเบิกค่าตัดขากางเกงสำนักงาน-ชาย ประจำปี {be_year}'
    ws['A1'].font = _font(True, 'FFFFFF', 14)
    ws['A1'].fill = _fill(NAVY)
    ws['A1'].alignment = _center()
    for c in range(1, 10):
        ws.cell(1, c).fill = _fill(NAVY)
    ws.append(['ID', 'รหัส', 'ชื่อ-สกุล', 'แผนก', 'ประเภท', 'ขนาด/จำนวน', 'จำนวนตัว', 'บาท/ตัว', 'รวม'])
    _style_header(ws, 2, 9)
    for i, r in enumerate(data['hemming_rows']):
        ws.append([i + 1, r['code'], r['name'], r['dept'], r['type'], r['detail'], r['qty'], r['fee'], r['total']])
        _style_row(ws, i + 3, 9, i % 2)
        ws.cell(i + 3, 9).number_format = '#,##0'
    total_row_i = ws.max_row + 1
    ws.cell(total_row_i, 3).value = 'รวมยอดการเบิกค่าตัดขากางเกงสำนักงานชาย'
    ws.cell(total_row_i, 9).value = data['kpis']['hemming_total']
    ws.cell(total_row_i, 9).number_format = '#,##0'
    _style_header(ws, total_row_i, 9, GOLD)
    for c in range(1, 10):
        ws.cell(total_row_i, c).font = _font(True, NAVY, 11)
    _widths(ws, [8, 12, 28, 28, 16, 26, 12, 12, 12])
    ws.freeze_panes = 'A3'

    # Extra production sheets
    ws = wb.create_sheet('ชุดเซ็ต ForPrint')
    headers = ['รหัส', 'ชื่อ-สกุล', 'แผนก', 'สินค้า', 'ขนาด', 'จำนวน', 'ตัดขา', 'หมายเหตุ']
    ws.append(headers)
    _style_header(ws, 1, 8)
    for i, r in enumerate(data['set_print']):
        ws.append([r['code'], r['name'], r['dept'], r['product'], r['size'], r['qty'], r['hemming'], r.get('shop') or None])
        _style_row(ws, i + 2, 8, i % 2)
        _mark_note(ws, i + 2, 8, r.get('shop'))
    _widths(ws, [12, 28, 28, 24, 28, 10, 10, 36])
    _append_blank_filter(ws)

    ws = wb.create_sheet('คำขอชุด')
    headers = ['เลขที่', 'รหัส', 'ชื่อ', 'แผนก', 'สถานะ', 'เสื้อ', 'กางเกง', 'ตัดขา (บาท)', 'วันที่', 'หมายเหตุพนักงาน', 'หมายเหตุส่งร้าน']
    ws.append(headers)
    _style_header(ws, 1, 11)
    for i, o in enumerate(data['orders']):
        ws.append([
            o.order_no,
            _code(o.user.employee_id) if o.user else '',
            o.user.name if o.user else '',
            o.user.department if o.user else '',
            STATUS_LABELS.get(o.status, o.status),
            o.shirt_total,
            o.pants_total,
            o.hemming_amount,
            o.submitted_at.strftime('%Y-%m-%d %H:%M') if o.submitted_at else '',
            (o.note or '').strip() or None,
            (o.admin_note or '').strip() or None,
        ])
        _style_row(ws, i + 2, 11, i % 2)
        _mark_note(ws, i + 2, 11, o.admin_note)
    _widths(ws, [16, 12, 28, 24, 14, 10, 10, 14, 18, 28, 36])
    _append_blank_filter(ws)
    _write_remark_sheet(wb, data)

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio


def _write_size_choice_sheet(wb, title, data, include_dept=False):
    ws = wb.create_sheet(title)
    w_sizes, m_sizes = POLO_WOMEN_SIZES, POLO_MEN_SIZES
    # group headers
    def merge_label(c1, c2, text):
        ws.merge_cells(start_row=1, start_column=c1, end_row=1, end_column=c2)
        cell = ws.cell(1, c1)
        cell.value = text
        cell.fill = _fill(GOLD)
        cell.font = _font(True, NAVY, 11)
        cell.alignment = _center()

    if include_dept:
        headers = ['รหัส', 'ชื่อ-สกุล', 'แผนก', 'เพศ', 'Id', 'เวลาที่เสร็จสมบูรณ์']
        merge_label(7, 16, 'เสื้อโปโลหญิง')
        merge_label(18, 24, 'กางเกงหญิง กระดุม 1 เม็ด')
        merge_label(26, 32, 'กางเกงหญิง กระดุม 2 เม็ด')
        merge_label(35, 43, 'เสื้อโปโลชาย')
        headers += [f'หญิง {s}' for s in w_sizes] + ['รวมเสื้อโปโลหญิง']
        headers += [f'หญิง 1 {s}' for s in FEMALE_PANT_SIZES] + ['รวมกางเกง 1 เม็ด']
        headers += [f'หญิง 2 {s}' for s in FEMALE_PANT_SIZES] + ['รวมกางเกง 2 เม็ด', 'หมายเหตุ กางเกงหญิง']
        headers += [f'ชาย {s}' for s in m_sizes] + ['รวมเสื้อโปโลชาย']
    else:
        headers = ['รหัส', 'ชื่อ-สกุล', 'Id', 'เวลาที่เสร็จสมบูรณ์']
        merge_label(5, 14, 'เสื้อโปโลหญิง')
        merge_label(16, 22, 'กางเกงหญิง กระดุม 1 เม็ด')
        merge_label(24, 30, 'กางเกงหญิง กระดุม 2 เม็ด')
        merge_label(33, 41, 'เสื้อโปโลชาย')
        headers += [f'หญิง {s}' for s in w_sizes] + ['รวมเสื้อโปโลหญิง']
        headers += [f'หญิง 1 {s}' for s in FEMALE_PANT_SIZES] + ['รวมกางเกง 1 เม็ด']
        headers += [f'หญิง 2 {s}' for s in FEMALE_PANT_SIZES] + ['รวมกางเกง 2 เม็ด', 'หมายเหตุ กางเกงหญิง']
        headers += [f'ชาย {s}' for s in m_sizes] + ['รวมเสื้อโปโลชาย']
    pant_columns = data['pant_columns']
    pant_labels = [data['male_labels'].get(t, t) for t in pant_columns]
    merge_label(len(headers) + 1, len(headers) + len(pant_columns), 'กางเกงชาย')
    headers += pant_labels + ['หมายเหตุส่งร้าน']
    ws.append(headers)
    _style_header(ws, 2, len(headers))
    for i, r in enumerate(data['polo_wide']):
        sum_w = sum(r['w'].values())
        sum_m = sum(r['m'].values())
        sum_p1 = sum(r['p1'].values())
        sum_p2 = sum(r['p2'].values())
        submitted = r['submitted'].strftime('%Y-%m-%d %H:%M') if r['submitted'] else ''
        if include_dept:
            row = [r['code'], r['name'], r['dept'], r['gender'], r['oid'] or '', submitted]
        else:
            row = [r['code'], r['name'], r['oid'] or '', submitted]
        row += [r['w'][s] or None for s in w_sizes] + [sum_w]
        row += [r['p1'][s] or None for s in FEMALE_PANT_SIZES] + [sum_p1]
        row += [r['p2'][s] or None for s in FEMALE_PANT_SIZES] + [sum_p2, r.get('p_note') or '']
        row += [r['m'][s] or None for s in m_sizes] + [sum_m]
        row += [r['pants_text'].get(t, '') for t in data['pant_columns']]
        row.append(r.get('shop_note') or None)
        ws.append(row)
        _style_row(ws, i + 3, len(headers), i % 2)
        _mark_note(ws, i + 3, len(headers), r.get('shop_note'))
    _widths(ws, [12, 26, 22, 10, 10, 18] + [8] * max(0, len(headers) - 6))
    ws.freeze_panes = 'A3'
    ws.auto_filter.ref = ws.dimensions
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def _write_shop_summary(wb, data):
    ws = wb.create_sheet('สรุปส่งร้าน')
    ws.merge_cells('C1:M1')
    ws.merge_cells('N1:W1')
    ws['C1'] = 'เสื้อ POLO หญิง'
    ws['N1'] = 'เสื้อ POLO ชาย'
    for cell in (ws['C1'], ws['N1']):
        cell.fill = _fill(GOLD)
        cell.font = _font(True, NAVY, 14)
        cell.alignment = _center()
    ws['B2'] = 'รายละเอียด'
    ws['B2'].fill = _fill(NAVY)
    ws['B2'].font = _font(True)
    ws['B2'].alignment = _center()
    ws['B2'].border = _border()
    labels = POLO_WOMEN_SIZES + ['รวมเสื้อโปโลหญิง'] + POLO_MEN_SIZES + ['รวมเสื้อโปโลชาย']
    for i, h in enumerate(labels, 3):
        cell = ws.cell(2, i, h)
        cell.fill = _fill(NAVY)
        cell.font = _font(True)
        cell.alignment = _center()
        cell.border = _border()
    w = data['shop_w']
    m = data['shop_m']
    w_vals = [w.get(s, 0) for s in POLO_WOMEN_SIZES]
    m_vals = [m.get(s, 0) for s in POLO_MEN_SIZES]
    rows = [
        ['จำนวนสั่งซื้อ'] + w_vals + [sum(w_vals)] + m_vals + [sum(m_vals)],
        ['สำรอง'] + [None] * len(POLO_WOMEN_SIZES) + [None] + [None] * len(POLO_MEN_SIZES) + [None],
        ['รวม'] + w_vals + [sum(w_vals)] + m_vals + [sum(m_vals)],
    ]
    for ri, vals in enumerate(rows):
        for ci, v in enumerate(vals, 2):
            cell = ws.cell(3 + ri, ci, v)
            cell.border = _border()
            cell.alignment = _center() if ci > 2 else _left()
            if ri == 2:
                cell.fill = _fill(GOLD)
                cell.font = _font(True, NAVY)
            elif ci == 2:
                cell.font = _font(True, NAVY, 11)
                cell.fill = _fill(CREAM)
    _widths(ws, [4, 22] + [8] * 22)
    ws.freeze_panes = 'C3'


def _write_pants_summary(wb, data):
    ws = wb.create_sheet('สรุปกางเกงสำนักงานชาย')
    matrix = data['pants_matrix']
    waists = WAIST_SIZES

    def write_block(start_row, title, left_type, right_type, left_label, right_label):
        end_col = 2 + len(waists) * 2 + 1
        ws.merge_cells(start_row=start_row, start_column=1, end_row=start_row, end_column=end_col)
        ws.cell(start_row, 1).value = title
        ws.cell(start_row, 1).fill = _fill(NAVY)
        ws.cell(start_row, 1).font = _font(True, 'FFFFFF', 13)
        ws.cell(start_row, 1).alignment = _center()
        r = start_row + 1
        ws.cell(r, 1).value = 'รายละเอียด'
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=2 + len(waists) - 1)
        ws.cell(r, 2).value = left_label
        ws.merge_cells(start_row=r, start_column=3 + len(waists), end_row=r, end_column=2 + len(waists) * 2)
        ws.cell(r, 3 + len(waists)).value = right_label
        for cell in (ws.cell(r, 1), ws.cell(r, 2), ws.cell(r, 3 + len(waists))):
            cell.fill = _fill(GOLD)
            cell.font = _font(True, NAVY, 11)
            cell.alignment = _center()
        r += 1
        ws.cell(r, 1).value = ''
        for i, w in enumerate(waists):
            ws.cell(r, 2 + i).value = int(w)
            ws.cell(r, 3 + len(waists) + i).value = int(w)
        ws.cell(r, 2 + len(waists)).value = 'รวม'
        ws.cell(r, 3 + len(waists) * 2).value = 'รวม'
        _style_header(ws, r, 2 + len(waists) * 2 + 1)
        left = matrix.get(left_type, {})
        right = matrix.get(right_type, {})
        lv = [left.get(w, 0) for w in waists]
        rv = [right.get(w, 0) for w in waists]
        r += 1
        vals = ['จำนวนสั่งซื้อ'] + lv + [sum(lv)] + rv + [sum(rv)]
        for ci, v in enumerate(vals, 1):
            cell = ws.cell(r, ci, v)
            cell.border = _border()
            cell.alignment = _center() if ci > 1 else _left()
        r += 1
        ws.cell(r, 1).value = 'สำรอง'
        ws.cell(r, 1).fill = _fill(CREAM)
        r += 1
        vals = ['รวมทั้งสิ้น'] + lv + [sum(lv)] + rv + [sum(rv)]
        for ci, v in enumerate(vals, 1):
            cell = ws.cell(r, ci, v)
            cell.border = _border()
            cell.fill = _fill(GOLD)
            cell.font = _font(True, NAVY)
            cell.alignment = _center() if ci > 1 else _left()
        return r + 2

    row = write_block(1, 'กางเกงสำนักงานชาย (ไม่จีบ)', 'ชายไม่จีบหนา', 'ชายไม่จีบบาง', 'ผ้าหนา', 'ผ้าบาง')
    row = write_block(row, 'กางเกงสำนักงานชาย (มีจีบ)', 'ชายมีจีบบาง', 'ชายมีจีบหนา', 'ผ้าบาง', 'ผ้าหนา')
    extras = data.get('extra_male_kinds') or []
    labels = data.get('male_labels') or {}
    index = 0
    while index < len(extras):
        left = extras[index]
        if index + 1 < len(extras):
            right = extras[index + 1]
            right_label = labels.get(right, right)
            index += 2
        else:
            right = '__none__'
            right_label = ''
            index += 1
        row = write_block(
            row, 'กางเกงโรงงาน', left, right,
            labels.get(left, left), right_label,
        )
    _widths(ws, [18] + [5] * 50)
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1


def _write_female_pants_summary(wb, data):
    ws = wb.create_sheet('สรุปกางเกงหญิง')
    sizes = data['female_sizes']
    kinds = data['female_kinds']
    matrix = data['female_matrix']
    headers = ['แบบ'] + sizes + ['รวม']
    ws.append(['รายงานจำนวนกางเกงผู้หญิง'] + [''] * (len(headers) - 1))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    ws['A1'].fill = _fill(NAVY)
    ws['A1'].font = _font(True, 'FFFFFF', 14)
    ws['A1'].alignment = _center()
    ws.append(headers)
    _style_header(ws, 2, len(headers))
    for i, kind in enumerate(kinds):
        vals = [matrix[kind].get(s, 0) for s in sizes]
        ws.append([kind] + vals + [sum(vals)])
        _style_row(ws, i + 3, len(headers), i % 2)
    total = [data['female_size_totals'].get(s, 0) for s in sizes]
    ws.append(['รวม'] + total + [sum(total)])
    _style_header(ws, ws.max_row, len(headers), GOLD)
    for c in range(1, len(headers) + 1):
        ws.cell(ws.max_row, c).font = _font(True, NAVY, 11)
    blank = ws.max_row + 2
    detail = ['รหัส', 'ชื่อ-สกุล', 'แผนก', 'แบบ', 'ไซซ์', 'จำนวน', 'หมายเหตุ']
    for ci, h in enumerate(detail, 1):
        cell = ws.cell(blank, ci, h)
        cell.fill = _fill(NAVY)
        cell.font = _font(True)
        cell.alignment = _center()
        cell.border = _border()
    for i, r in enumerate(data['female_print']):
        note = _join_note(r)
        ws.append([r['code'], r['name'], r['dept'], r['kind'], r['size'], r['qty'], note])
        _style_row(ws, blank + 1 + i, 7, i % 2)
        _mark_note(ws, blank + 1 + i, 7, note)
        if note:
            ws.row_dimensions[blank + 1 + i].height = 32
    _widths(ws, [22, 12, 10, 10, 10, 12, 24, 12, 10, 10])
    ws.freeze_panes = 'A3'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1


def workbook_bytes(campaign=None):
    data = assemble_uniform_report(campaign)
    return build_survey_workbook(data), data
