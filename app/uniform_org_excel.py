"""ส่งออก / นำเข้าการจัดกลุ่มชุดเป็น Excel พร้อมเก็บเวอร์ชันย้อนกลับ"""
from __future__ import annotations

import io
import json
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app import db
from app.models import UniformOrgRule, UniformOrgVersion, User
from app.uniform_catalog import normalize_emp_id
from app.uniform_org import SET_CHOICES, VALID_UNIFORM_GROUPS, clear_org_rule_cache

SHEET_RULES = 'กฎหน่วยงาน'
SHEET_PEOPLE = 'พนักงาน'
SHEET_HELP = 'วิธีใช้'

GROUP_LABEL = dict(SET_CHOICES)
LABEL_TO_GROUP = {label: code for code, label in SET_CHOICES}
LABEL_TO_GROUP.update({code: code for code in VALID_UNIFORM_GROUPS})

SOURCE_LABELS = {
    'baseline': 'เก็บก่อนเปลี่ยนแปลง',
    'upload': 'อัปโหลด Excel',
    'rollback': 'ย้อนเวอร์ชัน',
    'sync': 'ซิงก์รายชื่อ',
    'manual': 'แก้บนหน้าเว็บ',
}


def _canonical(payload):
    rules = sorted((r['org_unit_l3'], r['uniform_group']) for r in payload.get('rules') or [])
    people = sorted(
        (normalize_emp_id(p.get('employee_id')), p.get('org_unit_l3') or '', p.get('override') or '')
        for p in payload.get('people') or []
    )
    return json.dumps({'rules': rules, 'people': people}, ensure_ascii=False)


def snapshot_payload():
    rules = [
        {'org_unit_l3': row.org_unit_l3, 'uniform_group': row.uniform_group}
        for row in UniformOrgRule.query.order_by(UniformOrgRule.org_unit_l3).all()
    ]
    people = []
    users = User.query.order_by(User.employee_id).all()
    for user in users:
        if not (user.employee_id or '').strip():
            continue
        people.append({
            'employee_id': user.employee_id,
            'name': user.thai_name or user.name or '',
            'org_unit_l3': user.org_unit_l3 or '',
            'override': user.uniform_group_override or '',
        })
    return {'rules': rules, 'people': people}


def _next_version_no():
    current = db.session.query(db.func.max(UniformOrgVersion.version_no)).scalar()
    return int(current or 0) + 1


def _latest_version():
    return UniformOrgVersion.query.order_by(UniformOrgVersion.version_no.desc()).first()


def remember_current(user_id, note):
    """เก็บสถานะที่กำลังใช้อยู่ ถ้ายังไม่มีเวอร์ชันหรือมีแก้ที่ยังไม่ถูกบันทึก"""
    live = snapshot_payload()
    latest = _latest_version()
    if latest and _canonical(json.loads(latest.payload_json)) == _canonical(live):
        return latest
    source = 'baseline' if latest is None else 'manual'
    return _store_version(live, source, user_id, note=note)


def _store_version(payload, source, user_id, note=None, filename=None, restored_from_id=None):
    row = UniformOrgVersion(
        version_no=_next_version_no(),
        source=source,
        note=(note or '').strip()[:200] or None,
        filename=(filename or '').strip()[:255] or None,
        restored_from_id=restored_from_id,
        created_by_id=user_id,
        created_at=datetime.now(),
        payload_json=json.dumps(payload, ensure_ascii=False),
    )
    db.session.add(row)
    db.session.flush()
    return row


def apply_payload(payload):
    """ทับกฎและหน่วยงานของพนักงานที่มีบัญชี ตามไฟล์ทั้งก้อน ไม่สร้างผู้ใช้"""
    wanted_rules = {}
    for row in payload.get('rules') or []:
        name = (row.get('org_unit_l3') or '').strip()[:80]
        group = (row.get('uniform_group') or '').strip()
        if name and group in VALID_UNIFORM_GROUPS:
            wanted_rules[name] = group

    by_code = {}
    for user in User.query.all():
        code = normalize_emp_id(user.employee_id)
        if code:
            by_code.setdefault(code, user)

    assigned = 0
    cleared = 0
    seen_codes = set()
    for row in payload.get('people') or []:
        code = normalize_emp_id(row.get('employee_id'))
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        user = by_code.get(code)
        if not user:
            continue
        org = (row.get('org_unit_l3') or '').strip()[:80] or None
        override = (row.get('override') or '').strip() or None
        if override and override not in VALID_UNIFORM_GROUPS:
            override = None
        if org != (user.org_unit_l3 or None) or override != (user.uniform_group_override or None):
            if org or override:
                assigned += 1
            else:
                cleared += 1
        user.org_unit_l3 = org
        user.uniform_group_override = override

    for code, user in by_code.items():
        if code in seen_codes:
            continue
        if user.org_unit_l3 or user.uniform_group_override:
            user.org_unit_l3 = None
            user.uniform_group_override = None
            cleared += 1

    existing = {row.org_unit_l3: row for row in UniformOrgRule.query.all()}
    for name, group in wanted_rules.items():
        row = existing.get(name)
        if row:
            row.uniform_group = group
        else:
            db.session.add(UniformOrgRule(org_unit_l3=name, uniform_group=group))
    for name, row in existing.items():
        if name not in wanted_rules:
            db.session.delete(row)
    clear_org_rule_cache()
    return {
        'rules': len(wanted_rules),
        'people': len(seen_codes),
        'assigned': assigned,
        'cleared': cleared,
    }


def _group_from_cell(value, row_no, sheet):
    text = str(value or '').strip()
    if not text:
        return ''
    group = LABEL_TO_GROUP.get(text)
    if not group:
        raise ValueError(f'{sheet} แถว {row_no}: ไม่รู้จักชุด "{text}" ใช้ ชุดซาฟารี หรือ ชุดเอวจั๊ม / เวสปอยท์')
    return group


def parse_org_workbook(file_obj):
    try:
        wb = load_workbook(file_obj, data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError('เปิดไฟล์ Excel ไม่ได้ ใช้ไฟล์ .xlsx') from exc
    if SHEET_RULES not in wb.sheetnames or SHEET_PEOPLE not in wb.sheetnames:
        raise ValueError(f'ไฟล์ต้องมีชีต "{SHEET_RULES}" และ "{SHEET_PEOPLE}" — ดาวน์โหลดแบบฟอร์มจากหน้านี้แล้วแก้ทับ')

    rules = []
    seen_orgs = set()
    errors = []
    ws = wb[SHEET_RULES]
    for index, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        org = str(row[0] or '').strip() if row else ''
        raw_group = row[1] if row and len(row) > 1 else ''
        if not org and not str(raw_group or '').strip():
            continue
        if not org:
            errors.append(f'{SHEET_RULES} แถว {index}: ยังไม่ใส่หน่วยงานที่ 3')
            continue
        if org in seen_orgs:
            errors.append(f'{SHEET_RULES} แถว {index}: หน่วยงาน "{org}" ซ้ำ')
            continue
        try:
            group = _group_from_cell(raw_group, index, SHEET_RULES)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if not group:
            errors.append(f'{SHEET_RULES} แถว {index}: ยังไม่เลือกชุด')
            continue
        seen_orgs.add(org)
        rules.append({'org_unit_l3': org[:80], 'uniform_group': group})

    people = []
    seen_codes = set()
    known = {}
    for user in User.query.all():
        code = normalize_emp_id(user.employee_id)
        if code:
            known[code] = user
    ws = wb[SHEET_PEOPLE]
    for index, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        raw_code = row[0] if row else None
        org = str(row[2] or '').strip() if row and len(row) > 2 else ''
        raw_override = row[3] if row and len(row) > 3 else ''
        if raw_code is None and not org and not str(raw_override or '').strip():
            continue
        code = normalize_emp_id(raw_code)
        if not code:
            errors.append(f'{SHEET_PEOPLE} แถว {index}: ไม่มีรหัสพนักงาน')
            continue
        if code in seen_codes:
            errors.append(f'{SHEET_PEOPLE} แถว {index}: รหัส {raw_code} ซ้ำ')
            continue
        user = known.get(code)
        if not user:
            errors.append(f'{SHEET_PEOPLE} แถว {index}: ไม่พบบัญชีรหัส {raw_code} — เพิ่มพนักงานที่ระบบผู้ใช้กลางก่อน')
            continue
        try:
            override = _group_from_cell(raw_override, index, SHEET_PEOPLE)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if org and org not in seen_orgs:
            errors.append(f'{SHEET_PEOPLE} แถว {index}: หน่วยงาน "{org}" ยังไม่มีในชีตกฎ')
            continue
        seen_codes.add(code)
        people.append({
            'employee_id': user.employee_id,
            'name': user.thai_name or user.name or '',
            'org_unit_l3': org[:80],
            'override': override,
        })

    if errors:
        preview = ' · '.join(errors[:6])
        extra = f' และอีก {len(errors) - 6} จุด' if len(errors) > 6 else ''
        raise ValueError(f'ไฟล์ยังใช้ทับไม่ได้: {preview}{extra}')
    if not rules:
        raise ValueError('ชีตกฎหน่วยงานว่าง — ใส่หน่วยงานอย่างน้อย 1 แถว')
    return {'rules': rules, 'people': people}


def publish_workbook(file_obj, user_id, note=None, filename=None):
    payload = parse_org_workbook(file_obj)
    remember_current(user_id, 'ก่อนอัปโหลด Excel')
    latest = _latest_version()
    if latest and _canonical(json.loads(latest.payload_json)) == _canonical(payload):
        return {'changed': False, 'version': latest}
    stats = apply_payload(payload)
    version = _store_version(snapshot_payload(), 'upload', user_id, note=note, filename=filename)
    return {'changed': True, 'version': version, **stats}


def restore_version(version_id, user_id):
    source = UniformOrgVersion.query.get(int(version_id))
    if not source:
        raise ValueError('ไม่พบเวอร์ชันนี้')
    payload = json.loads(source.payload_json)
    remember_current(user_id, f'ก่อนย้อนไปเวอร์ชัน {source.version_no}')
    latest = _latest_version()
    if latest and _canonical(json.loads(latest.payload_json)) == _canonical(payload):
        return {'changed': False, 'version': latest}
    stats = apply_payload(payload)
    version = _store_version(
        snapshot_payload(),
        'rollback',
        user_id,
        note=f'ย้อนไปใช้เวอร์ชัน {source.version_no}',
        restored_from_id=source.id,
    )
    return {'changed': True, 'version': version, 'from_no': source.version_no, **stats}


def remember_before_sync(user_id):
    return remember_current(user_id, 'ก่อนซิงก์รายชื่อพนักงาน')


def store_after_sync(user_id):
    live = snapshot_payload()
    latest = _latest_version()
    if latest and _canonical(json.loads(latest.payload_json)) == _canonical(live):
        return latest
    return _store_version(live, 'sync', user_id, note='หลังซิงก์รายชื่อพนักงาน')


def version_rows(limit=30):
    rows = (
        UniformOrgVersion.query
        .order_by(UniformOrgVersion.version_no.desc())
        .limit(limit)
        .all()
    )
    live_key = _canonical(snapshot_payload())
    current_id = None
    for row in rows:
        try:
            if _canonical(json.loads(row.payload_json)) == live_key:
                current_id = row.id
                break
        except (TypeError, ValueError):
            continue
    out = []
    for row in rows:
        try:
            payload = json.loads(row.payload_json)
            rule_count = len(payload.get('rules') or [])
            people_count = sum(1 for p in payload.get('people') or [] if p.get('org_unit_l3') or p.get('override'))
        except (TypeError, ValueError):
            rule_count = 0
            people_count = 0
        out.append({
            'id': row.id,
            'version_no': row.version_no,
            'source': row.source,
            'source_label': SOURCE_LABELS.get(row.source, row.source),
            'note': row.note or '',
            'filename': row.filename or '',
            'created_at': row.created_at,
            'author': (row.author.thai_name or row.author.name) if row.author else '',
            'rule_count': rule_count,
            'people_count': people_count,
            'is_current': row.id == current_id,
        })
    return out


def _style_header(ws, headers):
    fill = PatternFill('solid', fgColor='152238')
    font = Font(color='FFFFFF', bold=True, name='Calibri')
    thin = Border(
        left=Side(style='thin', color='E7E5E4'),
        right=Side(style='thin', color='E7E5E4'),
        top=Side(style='thin', color='E7E5E4'),
        bottom=Side(style='thin', color='E7E5E4'),
    )
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(1, col, header)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(vertical='center')
        cell.border = thin
    ws.row_dimensions[1].height = 22
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"


def build_org_workbook(payload=None):
    payload = payload or snapshot_payload()
    wb = Workbook()
    people = wb.active
    people.title = SHEET_PEOPLE
    rules = wb.create_sheet(SHEET_RULES)
    help_sheet = wb.create_sheet(SHEET_HELP)
    _style_header(rules, ['หน่วยงานที่ 3', 'ชุด'])
    for index, row in enumerate(payload.get('rules') or [], start=2):
        rules.cell(index, 1, row.get('org_unit_l3') or '')
        rules.cell(index, 2, GROUP_LABEL.get(row.get('uniform_group'), row.get('uniform_group') or ''))
    rules.column_dimensions['A'].width = 36
    rules.column_dimensions['B'].width = 32
    set_list = '"' + ','.join(label for _code, label in SET_CHOICES) + '"'
    set_check = DataValidation(type='list', formula1=set_list, allow_blank=False)
    set_check.error = 'เลือกชุดจากรายการ'
    set_check.errorTitle = 'ชุดไม่ถูกต้อง'
    rules.add_data_validation(set_check)
    set_check.add('B2:B200')

    _style_header(people, ['รหัสพนักงาน', 'ชื่อ (ดูอย่างเดียว)', 'หน่วยงานที่ 3', 'ยกเว้นรายคน'])
    name_fill = PatternFill('solid', fgColor='F7F3EC')
    for index, row in enumerate(payload.get('people') or [], start=2):
        people.cell(index, 1, row.get('employee_id') or '')
        name_cell = people.cell(index, 2, row.get('name') or '')
        name_cell.fill = name_fill
        people.cell(index, 3, row.get('org_unit_l3') or '')
        people.cell(index, 4, GROUP_LABEL.get(row.get('override'), '') if row.get('override') else '')
    people.column_dimensions['A'].width = 18
    people.column_dimensions['B'].width = 32
    people.column_dimensions['C'].width = 36
    people.column_dimensions['D'].width = 32
    org_check = DataValidation(type='list', formula1=f"='{SHEET_RULES}'!$A$2:$A$200", allow_blank=True)
    people.add_data_validation(org_check)
    org_check.add('C2:C5000')
    override_check = DataValidation(type='list', formula1=set_list, allow_blank=True)
    override_check.error = 'เว้นว่างเพื่อใช้กฎหน่วยงาน หรือเลือกชุดที่บังคับรายคน'
    override_check.errorTitle = 'ยกเว้นรายคน'
    people.add_data_validation(override_check)
    override_check.add('D2:D5000')

    lines = [
        'วิธีใช้ไฟล์จัดกลุ่มชุด',
        '1. ชีตแรกคือรายชื่อพนักงานทั้งหมด แก้หน่วยงานหรือเพิ่มแถว แล้วอัปโหลดกลับทั้งไฟล์',
        '2. คอลัมน์ชุด และยกเว้นรายคน เลือกได้สองค่า: ชุดซาฟารี หรือ ชุดเอวจั๊ม / เวสปอยท์',
        '3. ยกเว้นรายคนเว้นว่าง = ใช้ชุดตามกฎหน่วยงาน',
        '4. เพิ่มหน่วยงานได้โดยเพิ่มแถวในชีตกฎ แล้วเลือกหน่วยงานนั้นในชีตพนักงาน',
        '5. เพิ่มพนักงานในไฟล์ได้เฉพาะรหัสที่มีบัญชีแล้ว บัญชีใหม่สร้างที่ระบบผู้ใช้กลาง',
        '6. อัปโหลดจะทับทั้งก้อน คนที่ไม่มีในไฟล์จะถูกเอาหน่วยงานและชุดรายคนออก',
        '7. ทุกครั้งที่อัปโหลดหรือย้อนกลับ ระบบเก็บเวอร์ชันไว้ ดาวน์โหลดหรือย้อนได้จากหน้าจัดกลุ่ม',
        '8. คอลัมน์ชื่อใช้ดูอย่างเดียว ระบบไม่นำชื่อจากไฟล์ไปแก้บัญชี',
    ]
    for index, line in enumerate(lines, start=1):
        cell = help_sheet.cell(index, 1, line)
        if index == 1:
            cell.font = Font(bold=True, size=14, color='152238')
    help_sheet.column_dimensions['A'].width = 110
    wb.active = people
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio


def workbook_for_version(version_id):
    if not version_id:
        return build_org_workbook(snapshot_payload()), 'จัดกลุ่มชุด-ปัจจุบัน.xlsx'
    row = UniformOrgVersion.query.get(int(version_id))
    if not row:
        raise ValueError('ไม่พบเวอร์ชันนี้')
    payload = json.loads(row.payload_json)
    name = f'จัดกลุ่มชุด-v{row.version_no}.xlsx'
    return build_org_workbook(payload), name
