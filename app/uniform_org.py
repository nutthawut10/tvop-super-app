"""หน่วยงานที่ 3 → ชุดยูนิฟอร์ม ใช้ร่วมกันทั้งแอปชุดและระบบผู้ใช้กลาง"""
from __future__ import annotations

import os

from flask import g, has_request_context

from app import db
from app.models import UniformOrgRule, User
from app.uniform_catalog import normalize_emp_id

VALID_UNIFORM_GROUPS = ('office_jl5', 'factory_jl1_4')
DEFAULT_ORG_RULES = (
    ('สำนักงาน', 'office_jl5'),
    ('สำนักงาน/โรงงาน', 'factory_jl1_4'),
)
SET_CHOICES = (
    ('office_jl5', 'ชุดซาฟารี'),
    ('factory_jl1_4', 'ชุดเอวจั๊ม / เวสปอยท์'),
)


def clear_org_rule_cache():
    if has_request_context() and hasattr(g, '_uf_org_rules'):
        delattr(g, '_uf_org_rules')


def org_rule_map():
    """ชื่อหน่วยงานที่ 3 → office_jl5 | factory_jl1_4"""
    if has_request_context() and hasattr(g, '_uf_org_rules'):
        return g._uf_org_rules
    mapping = {}
    try:
        for row in UniformOrgRule.query.all():
            name = (row.org_unit_l3 or '').strip()
            group = (row.uniform_group or '').strip()
            if name and group in VALID_UNIFORM_GROUPS:
                mapping[name] = group
    except Exception:
        mapping = {}
    if has_request_context():
        g._uf_org_rules = mapping
    return mapping


def employee_roster_path():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    path = os.path.join(root, 'information', 'รายชื่อพนักงาน.xls')
    return path if os.path.isfile(path) else None


def ensure_default_rules():
    """เพิ่มกฎเริ่มต้นถ้ายังไม่มีชื่อนี้ ไม่ทับชุดที่ admin แก้ไว้แล้ว"""
    created = 0
    for name, group in DEFAULT_ORG_RULES:
        row = UniformOrgRule.query.filter_by(org_unit_l3=name).first()
        if row:
            continue
        db.session.add(UniformOrgRule(org_unit_l3=name, uniform_group=group))
        created += 1
    if created:
        db.session.commit()
        clear_org_rule_cache()
    return created


def assign_user_uniform(user, org_unit_l3, override):
    """ตั้งหน่วยงานที่ 3 และชุดรายคนบนผู้ใช้ที่มีอยู่ ไม่สร้างผู้ใช้"""
    org = (org_unit_l3 or '').strip()[:80]
    if org:
        rule = UniformOrgRule.query.filter_by(org_unit_l3=org).first()
        if not rule:
            raise ValueError('ไม่พบหน่วยงานที่ 3 นี้ในกฎชุด — เพิ่มกฎที่หน้าจัดกลุ่มชุดก่อน')
    ov = (override or '').strip()
    if ov and ov not in VALID_UNIFORM_GROUPS:
        raise ValueError('ชุดที่ยกเว้นไม่ถูกต้อง')
    user.org_unit_l3 = org or None
    user.uniform_group_override = ov or None


def save_org_rule(name, group, rule_id=None):
    name = (name or '').strip()[:80]
    group = (group or '').strip()
    if not name:
        raise ValueError('กรุณาระบุชื่อหน่วยงานที่ 3')
    if group not in VALID_UNIFORM_GROUPS:
        raise ValueError('กรุณาเลือกชุด')
    if rule_id:
        row = UniformOrgRule.query.get(int(rule_id))
        if not row:
            raise ValueError('ไม่พบกฎนี้')
        clash = UniformOrgRule.query.filter(
            UniformOrgRule.org_unit_l3 == name,
            UniformOrgRule.id != row.id,
        ).first()
        if clash:
            raise ValueError('มีหน่วยงานนี้แล้ว')
        old = row.org_unit_l3
        row.org_unit_l3 = name
        row.uniform_group = group
        if old != name:
            User.query.filter_by(org_unit_l3=old).update({'org_unit_l3': name})
    else:
        if UniformOrgRule.query.filter_by(org_unit_l3=name).first():
            raise ValueError('มีหน่วยงานนี้แล้ว')
        row = UniformOrgRule(org_unit_l3=name, uniform_group=group)
        db.session.add(row)
    clear_org_rule_cache()
    return row


def delete_org_rule(rule_id):
    row = UniformOrgRule.query.get(int(rule_id))
    if not row:
        raise ValueError('ไม่พบกฎนี้')
    used = User.query.filter_by(org_unit_l3=row.org_unit_l3).count()
    if used:
        raise ValueError(f'ยังมีพนักงาน {used} คนในหน่วยงานนี้ — ย้ายหน่วยงานก่อนลบกฎ')
    db.session.delete(row)
    clear_org_rule_cache()


def _roster_rows(path):
    import pandas as pd

    df = pd.read_excel(path, header=0)
    rows = []
    for _, record in df.iterrows():
        code = normalize_emp_id(record.get('รหัสพนักงาน'))
        org = str(record.get('หน่วยงานที่3') or '').strip()
        if org.lower() == 'nan':
            org = ''
        org = org[:80]
        if not code or not org:
            continue
        first = str(record.get('ชื่อ') or '').strip()
        last = str(record.get('นามสกุล') or '').strip()
        if first.lower() == 'nan':
            first = ''
        if last.lower() == 'nan':
            last = ''
        rows.append({'code': code, 'org': org, 'name': f'{first} {last}'.strip()})
    return rows


def sync_org_units_from_excel(only_blank=False, path=None):
    """อัปเดตหน่วยงานที่ 3 ของผู้ใช้ที่มีบัญชีแล้ว ไม่สร้างผู้ใช้ และไม่แตะ override"""
    path = path or employee_roster_path()
    if not path:
        return {
            'ok': False,
            'matched': 0,
            'updated': 0,
            'unchanged': 0,
            'missing': [],
            'message': 'ไม่พบไฟล์ information/รายชื่อพนักงาน.xls',
        }
    rows = _roster_rows(path)
    by_key = {}
    for user in User.query.all():
        key = normalize_emp_id(user.employee_id)
        if key:
            by_key.setdefault(key, []).append(user)

    matched = updated = unchanged = 0
    missing = []
    for row in rows:
        found = by_key.get(row['code']) or []
        if not found:
            missing.append(row)
            continue
        matched += len(found)
        for user in found:
            current = (user.org_unit_l3 or '').strip()
            if only_blank and current:
                unchanged += 1
                continue
            if current == row['org']:
                unchanged += 1
                continue
            user.org_unit_l3 = row['org']
            updated += 1

    sample = ', '.join(
        f"{item['code']} {item['name']}".strip() for item in missing[:8]
    )
    extra = f' และอีก {len(missing) - 8} รายการ' if len(missing) > 8 else ''
    missing_bit = ''
    if missing:
        missing_bit = f' รหัสในไฟล์ที่ยังไม่มีบัญชี {len(missing)} รายการ (ไม่สร้างผู้ใช้)'
        if sample:
            missing_bit += f': {sample}{extra}'
    message = (
        f'จับคู่ได้ {matched} คน อัปเดตหน่วยงาน {updated} คน คงเดิม {unchanged} คน.'
        + missing_bit
    )
    return {
        'ok': True,
        'matched': matched,
        'updated': updated,
        'unchanged': unchanged,
        'missing': missing,
        'message': message,
    }
